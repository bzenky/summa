import dataclasses
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from summa import playlists, youtube
from summa.config import Length, Settings
from summa.store import Job, Source, Status, Store, Task
from summa.summarize import (
    AUTO_LANGUAGE,
    MAX_QUESTION_CHARS,
    OllamaUnavailable,
    SummaryError,
    answer,
    new_client,
    ollama_state,
)
from summa.web import WEB
from summa.worker import Worker, load_transcript

DIST = WEB / "dist"


class SiteFiles(StaticFiles):
    """The built site. Pages are revalidated on every load so an update shows up at once;
    Astro's assets have content hashes in their names, so they never change and are kept."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if path.startswith("_astro/"):
            response.headers["cache-control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["cache-control"] = "no-cache"
        return response

# Hosts that only this machine can reach. Bound to one of them, the server also refuses
# requests whose Host header names anything else, which stops DNS rebinding.
LOOPBACK = ("localhost", "127.0.0.1")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")

NOT_BUILT = (
    "<!doctype html><title>summa</title><h1>The web UI is not built</h1>"
    "<p>Install Node.js, then restart <code>summa serve</code>. It builds the UI on start.</p>"
)


Language = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class NewJob(BaseModel):
    url: str
    language: Language | None = None
    source: Source = Source.CAPTIONS
    length: Length = Length.STANDARD


class Requeue(BaseModel):
    language: Language | None = None
    source: Source | None = None
    length: Length | None = None
    translate: bool = False


class Ask(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
    ]


def _json(job: Job) -> dict:
    return asdict(job)


def create_app(
    settings: Settings | None = None, start_worker: bool = True, host: str = "127.0.0.1"
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = Store(settings.db_path)
    worker = Worker(store, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.recover()
        if start_worker:
            worker.start()
        yield
        worker.stop()

    app = FastAPI(title="summa", lifespan=lifespan)

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        # Browsers send Origin with every cross-site POST, even ones that need no
        # preflight, so a page on another site could otherwise cancel or requeue jobs.
        origin = request.headers.get("origin")
        if (
            request.method not in SAFE_METHODS
            and origin is not None
            and urlsplit(origin).netloc != request.headers.get("host")
        ):
            return JSONResponse({"detail": "Cross-origin request refused"}, status_code=403)
        return await call_next(request)

    if host in LOOPBACK:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOOPBACK))

    def existing(job_id: int) -> Job:
        job = store.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job")
        return job

    @app.post("/api/jobs", status_code=201)
    def add_job(body: NewJob):
        try:
            job = store.enqueue(body.url, body.language or settings.language, body.source, body.length)
        except ValueError as e:
            raise HTTPException(400, str(e))
        worker.wake()
        return _json(job)

    @app.post("/api/playlists", status_code=201)
    def add_playlist(body: NewJob):
        try:
            result = playlists.queue(
                store, body.url, body.language or settings.language, body.source, body.length,
                settings.cookies,
            )
        except ValueError as e:
            raise HTTPException(400, str(e))
        except youtube.YouTubeBlocked as e:
            raise HTTPException(502, str(e))
        worker.wake()
        return dataclasses.asdict(result)

    @app.get("/api/config")
    def get_config():
        return {"default_language": settings.language}

    @app.get("/api/status")
    def get_status():
        with new_client() as client:
            return {"model": settings.model, "ollama": ollama_state(settings, client)}

    @app.get("/api/jobs")
    def list_jobs():
        return [_json(j) for j in store.list_jobs()]

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: int):
        return _json(existing(job_id))

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: int):
        existing(job_id)
        store.delete(job_id)

    @app.post("/api/jobs/{job_id}/requeue")
    def requeue_job(job_id: int, body: Requeue | None = None):
        current = existing(job_id)
        body = body or Requeue()
        task = Task.SUMMARIZE
        if body.translate:
            if current.status is not Status.DONE or current.summary is None:
                raise HTTPException(409, "Only a finished summary can be translated")
            if not body.language or body.language == AUTO_LANGUAGE:
                raise HTTPException(400, "Choose a language to translate into")
            if body.source not in (None, current.summary.source):
                raise HTTPException(400, "Translating keeps the transcript source")
            if body.length not in (None, current.summary.length):
                raise HTTPException(400, "Translating keeps the summary length")
            task = Task.TRANSLATE
        job = store.requeue(job_id, body.language, body.source, task, body.length)
        if job is None:
            raise HTTPException(409, "Job is already queued or running")
        worker.wake()
        return _json(job)

    @app.get("/api/jobs/{job_id}/questions")
    def list_questions(job_id: int):
        job = existing(job_id)
        return {"questions": [asdict(q) for q in store.questions(job.id)]}

    @app.post("/api/jobs/{job_id}/questions", status_code=201)
    def ask(job_id: int, body: Ask):
        job = existing(job_id)
        if job.summary is None:
            raise HTTPException(409, "Summarize the video before asking about it")
        # Answer from the transcript the summary was made from. Captions saved before
        # summa kept them are fetched once; a missing audio transcript would mean
        # transcribing for minutes inside this request, so that is refused.
        source = job.summary.source
        if source is Source.AUDIO and store.transcript(job.id, source) is None:
            raise HTTPException(409, "Re-summarize the video before asking about it")
        job_settings = dataclasses.replace(settings, language=job.language or settings.language)
        try:
            transcript = load_transcript(
                dataclasses.replace(job, source=source), store, job_settings, lambda label: None
            )
            with new_client() as client:
                reply = answer(body.question, transcript.segments, job.title, settings, client)
        except youtube.NoCaptions:
            raise HTTPException(502, "YouTube no longer has captions for this video")
        except (youtube.YouTubeBlocked, OllamaUnavailable, SummaryError) as e:
            raise HTTPException(502, str(e))
        return asdict(store.add_question(job.id, body.question, reply, settings.model))

    @app.delete("/api/jobs/{job_id}/questions/{question_id}", status_code=204)
    def delete_question(job_id: int, question_id: int):
        if not store.delete_question(job_id, question_id):
            raise HTTPException(404, "No such question")

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: int):
        existing(job_id)
        job = store.request_cancel(job_id)
        if job is None:
            raise HTTPException(409, "Job is not queued or running")
        return _json(job)

    if DIST.is_dir():
        app.mount("/", SiteFiles(directory=DIST, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse)
        def not_built():
            return HTMLResponse(NOT_BUILT, status_code=503)

    return app
