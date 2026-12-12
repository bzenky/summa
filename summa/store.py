import dataclasses
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from summa.config import Length
from summa.progress import Progress
from summa.summarize import Summary
from summa.youtube import Chapter, Metadata, Source, Transcript, parse_video_id


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    NO_CAPTIONS = "no_captions"
    FAILED = "failed"


class Task(StrEnum):
    SUMMARIZE = "summarize"
    TRANSLATE = "translate"


_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    video_id TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    title TEXT,
    duration_s INTEGER,
    chapters_json TEXT,
    status TEXT NOT NULL CHECK(status IN ({", ".join(f"'{s.value}'" for s in Status)})),
    error TEXT,
    progress TEXT,
    language TEXT,
    result_json TEXT,
    model TEXT,
    source TEXT NOT NULL DEFAULT 'captions',
    length TEXT NOT NULL DEFAULT 'standard',
    task TEXT NOT NULL DEFAULT 'summarize',
    transcript_json TEXT,
    parts_json TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    created_at TEXT,
    updated_at TEXT
)
"""


_QUESTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    model TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Question:
    id: int
    job_id: int
    question: str
    answer: str
    model: str
    created_at: str


@dataclass(frozen=True)
class Job:
    id: int
    video_id: str
    url: str
    title: str | None
    duration_s: int | None
    chapters: tuple[Chapter, ...] | None
    status: Status
    error: str | None
    progress: Progress | None
    language: str | None
    summary: Summary | None
    model: str | None
    source: Source
    length: Length
    task: Task
    cancel_requested: bool
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Job":
        raw = row["result_json"]
        return cls(
            id=row["id"],
            video_id=row["video_id"],
            url=row["url"],
            title=row["title"],
            duration_s=row["duration_s"],
            chapters=(
                tuple(Chapter(**c) for c in json.loads(row["chapters_json"]))
                if row["chapters_json"] is not None else None
            ),
            status=Status(row["status"]),
            error=row["error"],
            progress=Progress.from_json(row["progress"]) if row["progress"] else None,
            language=row["language"],
            summary=Summary.from_json(raw) if raw else None,
            model=row["model"],
            source=Source(row["source"]),
            length=Length(row["length"]),
            task=Task(row["task"]),
            cancel_requested=bool(row["cancel_requested"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(_SCHEMA)
            conn.execute(_QUESTIONS_SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
            for column in ("progress", "language", "transcript_json", "parts_json", "chapters_json"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")
            if "source" not in columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN source TEXT NOT NULL DEFAULT 'captions'")
            if "length" not in columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN length TEXT NOT NULL DEFAULT 'standard'")
            if "task" not in columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN task TEXT NOT NULL DEFAULT 'summarize'")
            if "cancel_requested" not in columns:
                conn.execute(
                    "ALTER TABLE jobs ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0"
                )
            # transcript_json used to hold one Whisper transcript as [[start, text], ...].
            # It now holds a transcript per source, so wrap those as the audio one.
            conn.execute(
                "UPDATE jobs SET transcript_json=json_object('audio', json_object("
                "'source', 'audio', 'language', NULL, 'segments', "
                "(SELECT json_group_array(json_object('start', s.value->>0, 'text', s.value->>1)) "
                "FROM json_each(transcript_json) AS s))) "
                "WHERE json_type(transcript_json)='array'"
            )

    @contextmanager
    def _conn(self):
        with closing(sqlite3.connect(self.db_path, timeout=30)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                yield conn

    def _one(self, conn: sqlite3.Connection, sql: str, *args) -> Job | None:
        row = conn.execute(sql, args).fetchone()
        return Job.from_row(row) if row else None

    def enqueue(
        self, url: str, language: str, source: Source = Source.CAPTIONS,
        length: Length = Length.STANDARD,
    ) -> Job:
        video_id = parse_video_id(url)
        now = _now()
        choice = (language, source, length)
        changed = "(language IS NOT ? OR source IS NOT ? OR length IS NOT ?)"
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO jobs(video_id, url, status, language, source, length, created_at, updated_at) "
                "VALUES(?, ?, 'queued', ?, ?, ?, ?, ?) ON CONFLICT(video_id) DO NOTHING",
                (video_id, url.strip(), *choice, now, now),
            )
            conn.execute(
                "UPDATE jobs SET status='queued', task='summarize', error=NULL, language=?, source=?, "
                "length=?, updated_at=? WHERE video_id=? AND status='failed'",
                (*choice, now, video_id),
            )
            conn.execute(
                "UPDATE jobs SET task='summarize', language=?, source=?, length=?, updated_at=? "
                f"WHERE video_id=? AND status='queued' AND {changed}",
                (*choice, now, video_id, *choice),
            )
            conn.execute(
                "UPDATE jobs SET status='queued', task='summarize', error=NULL, progress=NULL, "
                "language=?, source=?, length=?, updated_at=? WHERE video_id=? "
                f"AND status IN ('done', 'no_captions') AND {changed}",
                (*choice, now, video_id, *choice),
            )
            return self._one(conn, "SELECT * FROM jobs WHERE video_id=?", video_id)

    def claim_next(self) -> Job | None:
        with self._conn() as conn:
            return self._one(
                conn,
                "UPDATE jobs SET status='running', updated_at=? WHERE id = "
                "(SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1) RETURNING *",
                _now(),
            )

    def claim(self, job_id: int) -> Job | None:
        with self._conn() as conn:
            return self._one(
                conn,
                "UPDATE jobs SET status='running', updated_at=? "
                "WHERE id=? AND status='queued' RETURNING *",
                _now(),
                job_id,
            )

    def set_metadata(self, job_id: int, meta: Metadata) -> None:
        chapters_json = (
            json.dumps([dataclasses.asdict(c) for c in meta.chapters])
            if meta.chapters is not None else None
        )
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET title=COALESCE(?, title), duration_s=COALESCE(?, duration_s), "
                "chapters_json=COALESCE(?, chapters_json), updated_at=? WHERE id=?",
                (meta.title, meta.duration_s, chapters_json, _now(), job_id),
            )

    def set_progress(self, job_id: int, progress: Progress) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET progress=?, updated_at=? WHERE id=? AND status='running'",
                (progress.to_json(), _now(), job_id),
            )

    def _set_status(self, job_id: int, status: Status, **fields) -> None:
        columns = {
            "status": status.value, "updated_at": _now(), "progress": None, "cancel_requested": 0,
            **fields,
        }
        assignments = ", ".join(f"{c}=?" for c in columns)
        with self._conn() as conn:
            conn.execute(f"UPDATE jobs SET {assignments} WHERE id=?", (*columns.values(), job_id))

    def finish(self, job_id: int, summary: Summary, model: str) -> None:
        self._set_status(
            job_id, Status.DONE, result_json=summary.to_json(), model=model, error=None,
            parts_json=None,
        )

    def mark_no_captions(self, job_id: int) -> None:
        self._set_status(job_id, Status.NO_CAPTIONS)

    def fail(self, job_id: int, error: str) -> None:
        self._set_status(job_id, Status.FAILED, error=error)

    def request_cancel(self, job_id: int) -> Job | None:
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = self._one(conn, "SELECT * FROM jobs WHERE id=?", job_id)
            if job is None or job.status not in (Status.QUEUED, Status.RUNNING):
                return None
            if job.status is Status.QUEUED:
                self._restore(conn, job)
            else:
                conn.execute("UPDATE jobs SET cancel_requested=1 WHERE id=?", (job_id,))
            return self._one(conn, "SELECT * FROM jobs WHERE id=?", job_id)

    def cancel_requested(self, job_id: int) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
        return bool(row and row["cancel_requested"])

    def mark_cancelled(self, job_id: int) -> None:
        with self._conn() as conn:
            if job := self._one(conn, "SELECT * FROM jobs WHERE id=?", job_id):
                self._restore(conn, job)

    @staticmethod
    def _restore(conn: sqlite3.Connection, job: Job) -> None:
        if job.summary:
            status, error = Status.DONE, None
            language, source = job.summary.language or job.language, job.summary.source
            length = job.summary.length
        else:
            status, error = Status.FAILED, "Cancelled"
            language, source, length = job.language, job.source, job.length
        conn.execute(
            "UPDATE jobs SET status=?, error=?, language=?, source=?, length=?, progress=NULL, "
            "cancel_requested=0, updated_at=? WHERE id=?",
            (status, error, language, source, length, _now(), job.id),
        )

    def recover(self) -> None:
        with self._conn() as conn:
            for job in [
                Job.from_row(r)
                for r in conn.execute(
                    "SELECT * FROM jobs WHERE status='running' AND cancel_requested=1"
                )
            ]:
                self._restore(conn, job)
            conn.execute(
                "UPDATE jobs SET status='queued', progress=NULL, updated_at=? WHERE status='running'", (_now(),)
            )

    def requeue(
        self,
        job_id: int,
        language: str | None = None,
        source: Source | None = None,
        task: Task = Task.SUMMARIZE,
        length: Length | None = None,
    ) -> Job | None:
        with self._conn() as conn:
            return self._one(
                conn,
                "UPDATE jobs SET status='queued', task=?, error=NULL, progress=NULL, "
                "language=COALESCE(?, language), source=COALESCE(?, source), "
                "length=COALESCE(?, length), updated_at=? "
                "WHERE id=? AND status IN ('done', 'failed', 'no_captions') RETURNING *",
                task,
                language,
                source,
                length,
                _now(),
                job_id,
            )

    def transcript(self, job_id: int, source: Source) -> Transcript | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT transcript_json->? AS raw FROM jobs WHERE id=?", (f"$.{source}", job_id)
            ).fetchone()
        return Transcript.from_json(row["raw"]) if row and row["raw"] else None

    def save_transcript(self, job_id: int, transcript: Transcript) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET transcript_json="
                "json_set(COALESCE(transcript_json, '{}'), ?, json(?)) WHERE id=?",
                (f"$.{transcript.source}", transcript.to_json(), job_id),
            )

    def parts(self, job_id: int) -> dict[str, Summary]:
        """Parts that a failed or interrupted run already summarized, by request key."""
        with self._conn() as conn:
            row = conn.execute("SELECT parts_json FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row or not row["parts_json"]:
            return {}
        return {key: Summary.from_json(raw) for key, raw in json.loads(row["parts_json"]).items()}

    def save_part(self, job_id: int, key: str, part: Summary) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET parts_json=json_set(COALESCE(parts_json, '{}'), ?, ?) WHERE id=?",
                (f"$.{key}", part.to_json(), job_id),
            )

    def list_jobs(self) -> list[Job]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC").fetchall()
        return [Job.from_row(r) for r in rows]

    def get(self, job_id: int) -> Job | None:
        with self._conn() as conn:
            return self._one(conn, "SELECT * FROM jobs WHERE id=?", job_id)

    def delete(self, job_id: int) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM questions WHERE job_id=?", (job_id,))
            conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))

    def add_question(self, job_id: int, question: str, answer: str, model: str) -> Question:
        with self._conn() as conn:
            row = conn.execute(
                "INSERT INTO questions(job_id, question, answer, model, created_at) "
                "VALUES(?, ?, ?, ?, ?) RETURNING *",
                (job_id, question, answer, model, _now()),
            ).fetchone()
        return Question(**row)

    def questions(self, job_id: int) -> list[Question]:
        """A job's questions, newest first."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM questions WHERE job_id=? ORDER BY id DESC", (job_id,)
            ).fetchall()
        return [Question(**r) for r in rows]

    def delete_question(self, job_id: int, question_id: int) -> bool:
        with self._conn() as conn:
            cur = conn.execute(
                "DELETE FROM questions WHERE id=? AND job_id=?", (question_id, job_id)
            )
        return cur.rowcount > 0
