import bisect
import dataclasses
import hashlib
import itertools
import json
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum

import httpx

from summa.config import Length, Settings
from summa.progress import OnProgress, Progress, Step
from summa.youtube import Chapter, Segment, Source

BLOCK_SECONDS = 30
CHARS_PER_TOKEN = 3.5
RESERVED_TOKENS = 3000
MAX_OUTPUT_TOKENS = 2000
CHUNK_TOKENS = 2000
AUTO_LANGUAGE = "auto"

log = logging.getLogger(__name__)


class OllamaUnavailable(Exception):
    pass


class SummaryError(Exception):
    pass


@dataclass(frozen=True)
class Shape:
    """How much a summary of one length holds."""
    topics: int
    # Topics asked of each part of a long video, before and after spreading `topics` over them.
    part_topics: tuple[int, int]
    paragraphs: tuple[int, int]
    # The paragraphs and explanations as the prompts ask for them.
    paragraphs_text: str
    part_paragraphs: int
    part_paragraphs_text: str
    explanation_text: str


SHAPES = {
    Length.SHORT: Shape(
        topics=5, part_topics=(1, 2), paragraphs=(1, 1), paragraphs_text="one short paragraph",
        part_paragraphs=1, part_paragraphs_text="one short paragraph",
        explanation_text="a one-line explanation",
    ),
    Length.STANDARD: Shape(
        topics=12, part_topics=(2, 4), paragraphs=(2, 4), paragraphs_text="2 to 4 short paragraphs",
        part_paragraphs=1, part_paragraphs_text="one short paragraph",
        explanation_text="a one-line explanation",
    ),
    Length.DETAILED: Shape(
        topics=18, part_topics=(3, 6), paragraphs=(4, 6), paragraphs_text="4 to 6 paragraphs",
        part_paragraphs=2, part_paragraphs_text="two paragraphs",
        explanation_text="an explanation of two or three sentences",
    ),
}


@dataclass(frozen=True)
class Topic:
    title: str
    explanation: str
    start: str | None


@dataclass(frozen=True)
class Summary:
    topics: list[Topic]
    summary: str
    language: str | None = None
    source: Source = Source.CAPTIONS
    # The language of the transcript it was made from, as a code like "pt" or "en-US".
    video_language: str | None = None
    length: Length = Length.STANDARD

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> "Summary":
        try:
            data = json.loads(raw)
            topics = [
                Topic(str(t["title"]), str(t["explanation"]), t.get("start") or None)
                for t in data["topics"]
            ]
            source = Source(data.get("source", Source.CAPTIONS))
            return cls(
                topics, str(data["summary"]), data.get("language"), source, data.get("video_language"),
                Length(data.get("length", Length.STANDARD)),
            )
        except (ValueError, KeyError, TypeError) as e:
            raise SummaryError(f"Model returned an unusable summary: {e}") from e


def _schema(max_topics: int, paragraphs: tuple[int, int]) -> dict:
    properties = {}
    if max_topics:
        properties["topics"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "start": {"type": "string"},
                },
                "required": ["title", "explanation", "start"],
            },
            "minItems": 1,
            "maxItems": max_topics,
        }
    properties["summary"] = {
        "type": "array",
        "items": {"type": "string"},
        "minItems": paragraphs[0],
        "maxItems": paragraphs[1],
    }
    return {"type": "object", "properties": properties, "required": list(properties)}




def _seconds(timestamp: str | None) -> float:
    try:
        total = 0
        for part in (timestamp or "").split(":"):
            total = total * 60 + int(part)
        return total
    except ValueError:
        return math.inf


def _in_time_order(summary: Summary) -> Summary:
    return dataclasses.replace(summary, topics=sorted(summary.topics, key=lambda t: _seconds(t.start)))


def format_timestamp(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def render_blocks(segments: list[Segment]) -> list[str]:
    blocks: list[tuple[float, list[str]]] = []
    for seg in segments:
        if not blocks or seg.start - blocks[-1][0] >= BLOCK_SECONDS:
            blocks.append((seg.start, []))
        blocks[-1][1].append(seg.text.replace("\n", " ").strip())
    return [f"[{format_timestamp(start)}] {' '.join(texts)}" for start, texts in blocks]


def _tokens(text: str) -> float:
    return len(text) / CHARS_PER_TOKEN


def _chunks(blocks: list[str], budget: float) -> list[list[str]]:
    costs = [_tokens(b) + 1 for b in blocks]
    target = sum(costs) / math.ceil(sum(costs) / budget) if costs else budget
    chunks: list[list[str]] = [[]]
    used = 0.0
    for block, cost in zip(blocks, costs):
        if chunks[-1] and used + cost > target * 1.05:
            chunks.append([])
            used = 0.0
        chunks[-1].append(block)
        used += cost
    return chunks


def _body(prompt: str, schema: dict, settings: Settings, system: str | None = None) -> dict:
    options = {"num_ctx": settings.num_ctx, "temperature": 0.2, "num_predict": MAX_OUTPUT_TOKENS}
    if settings.num_gpu is not None:
        options["num_gpu"] = settings.num_gpu
    if settings.seed is not None:
        options["seed"] = settings.seed
    return {
        "model": settings.model,
        "stream": False,
        "keep_alive": "10m",
        # Ollama otherwise fits an oversized request by silently dropping text: the start
        # of the prompt, or older context once the answer fills the window. Fail instead.
        "truncate": False,
        "shift": False,
        "format": schema,
        "options": options,
        "messages": [
            {"role": "system", "content": system or _system(settings)},
            {"role": "user", "content": prompt},
        ],
    }


def _key(body: dict) -> str:
    """Identify a request by everything sent to the model, so any change to it misses."""
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _chat(
    prompt: str, schema: dict, settings: Settings, client: httpx.Client, system: str | None = None
) -> Summary:
    return _send(_body(prompt, schema, settings, system), settings, client)


def _send(body: dict, settings: Settings, client: httpx.Client) -> Summary:
    data = _post_chat(body, settings, client)
    try:
        paragraphs = [str(p).strip() for p in data["summary"] if str(p).strip()]
        topics = data.get("topics", [])
    except (KeyError, TypeError) as e:
        raise SummaryError(f"Unexpected Ollama response: {str(data)[:200]}") from e
    return Summary.from_json(json.dumps({"topics": topics, "summary": "\n\n".join(paragraphs)}))


def _post_chat(body: dict, settings: Settings, client: httpx.Client) -> dict:
    """Send a request built by _body and return the JSON object the model answered with."""
    url = settings.ollama_url
    try:
        resp = client.post(
            f"{url}/api/chat",
            json=body,
            timeout=httpx.Timeout(settings.ollama_timeout_s, connect=10),
        )
    except httpx.ReadTimeout as e:
        raise SummaryError(
            f"Ollama did not answer within {settings.ollama_timeout_s} s. "
            "Raise SUMMA_OLLAMA_TIMEOUT if your model needs longer."
        ) from e
    except httpx.TransportError as e:
        raise OllamaUnavailable(f"Ollama not reachable at {url}") from e
    if resp.status_code == 404:
        raise OllamaUnavailable(
            f"Model {settings.model!r} not found on Ollama. Run: ollama pull {settings.model}"
        )
    if resp.status_code == 400 and "context" in resp.text:
        raise SummaryError(
            f"The request does not fit the {settings.num_ctx}-token context. Raise SUMMA_NUM_CTX. "
            f"Ollama said: {resp.text[:200]}"
        )
    if resp.status_code >= 400:
        raise SummaryError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        reply = resp.json()
        if reply.get("done_reason") == "length":
            if reply.get("eval_count", 0) < MAX_OUTPUT_TOKENS:
                raise SummaryError(
                    f"The model's answer filled the {settings.num_ctx}-token context before "
                    "finishing. Raise SUMMA_NUM_CTX."
                )
            raise SummaryError(
                f"The model's answer passed {MAX_OUTPUT_TOKENS} tokens without finishing, "
                "so it was stopped."
            )
        data = json.loads(reply["message"]["content"])
        if not isinstance(data, dict):
            raise TypeError("not a JSON object")
    except (ValueError, KeyError, TypeError) as e:
        raise SummaryError(f"Unexpected Ollama response: {resp.text[:200]}") from e
    return data


def _system(settings: Settings) -> str:
    if settings.language == AUTO_LANGUAGE:
        language = "Write everything in the same language as the transcript."
    else:
        language = f"Write everything in {settings.language}."
    return (
        "You summarize YouTube video transcripts. Reply only with JSON matching the schema. "
        f"Each topic has a short title, {SHAPES[settings.length].explanation_text}, and a start timestamp "
        "copied exactly from one of the bracketed timestamps you were given. Never invent "
        "or round a timestamp. The summary is a list of paragraphs. Leave out sponsor reads, "
        "ads and requests to like or subscribe: they are not what the video is about. "
        + language
    )


def _stamp(block: str) -> str:
    return block[1:block.index("]")]


def _span(blocks: list[str]) -> str:
    return f"{_stamp(blocks[0])} to {_stamp(blocks[-1])}"


def _snap_stamp(stamp: str | None, stamps: list[str]) -> str:
    """The block timestamp in `stamps` whose block holds `stamp`."""
    # Models sometimes copy the brackets around a timestamp along with it.
    stamp = (stamp or "").strip(" []")
    if stamp in stamps:
        return stamp
    seconds = _seconds(stamp)
    if seconds == math.inf:
        return stamps[0]
    if seconds > _seconds(stamps[-1]) + BLOCK_SECONDS and stamp.count(":") == 2:
        # Past the end of the video: models sometimes add a field to MM:SS ("01:38:17").
        seconds = _seconds(stamp.rsplit(":", 1)[0])
    return stamps[max(0, bisect.bisect_right([_seconds(s) for s in stamps], seconds) - 1)]


def _snap(summary: Summary, blocks: list[str], on_snap: Callable[[int], None]) -> Summary:
    """Move each topic's start onto the block of `blocks` that holds it.

    A time between two blocks goes to the earlier one, since that block's text covers it.
    Times outside the range clamp to its first or last block; unreadable ones go to the first.
    """
    stamps = [_stamp(b) for b in blocks]
    topics, moved = [], 0
    for topic in summary.topics:
        start = _snap_stamp(topic.start, stamps)
        topics.append(dataclasses.replace(topic, start=start))
        # Brackets copied around a right timestamp do not count as a wrong one.
        moved += start != (topic.start or "").strip(" []")
    if moved:
        log.warning(
            "Snapped %d of %d topic timestamps to transcript blocks (%s)",
            moved, len(topics), _span(blocks),
        )
    on_snap(moved)
    return dataclasses.replace(summary, topics=topics)


def _transcript(title: str | None, blocks: list[str]) -> str:
    return (
        f"Video title: {title or 'unknown'}\n\n"
        "Transcript (timestamp in brackets):\n" + "\n".join(blocks) + "\n\n"
    )


def _whole(title: str | None, blocks: list[str], settings: Settings, client: httpx.Client) -> Summary:
    shape = SHAPES[settings.length]
    prompt = _transcript(title, blocks) + (
        f"List the key topics in order, covering the whole transcript from {_span(blocks)} "
        f"evenly, not just its beginning. Then write a summary of {shape.paragraphs_text}."
    )
    return _chat(prompt, _schema(shape.topics, shape.paragraphs), settings, client)


def _part_body(title: str | None, blocks: list[str], max_topics: int, settings: Settings) -> dict:
    shape = SHAPES[settings.length]
    prompt = _transcript(title, blocks) + (
        f"This is one part of a longer video, from {_span(blocks)}. List its 1 to {max_topics} main "
        f"topics in order, spread across the whole part. Then write {shape.part_paragraphs_text}."
    )
    paragraphs = (shape.part_paragraphs, shape.part_paragraphs)
    return _body(prompt, _schema(max_topics, paragraphs), settings)


def _merge(
    title: str | None, chunks: list[list[str]], parts: list[Summary], settings: Settings,
    client: httpx.Client,
) -> Summary:
    shape = SHAPES[settings.length]
    sections = "\n\n".join(
        f"Part {i} ({_span(chunk)}):\n"
        + "\n".join(f"- {t.title}: {t.explanation}" for t in p.topics)
        + f"\n{p.summary}"
        for i, (chunk, p) in enumerate(zip(chunks, parts), 1)
    )
    prompt = (
        f"Video title: {title or 'unknown'}\n\n"
        "These are notes on consecutive parts of one video.\n\n"
        f"{sections}\n\n"
        f"Write a summary of the whole video in {shape.paragraphs_text}, "
        "covering the beginning, middle and end."
    )
    merged = _chat(prompt, _schema(0, shape.paragraphs), settings, client)
    return Summary([t for p in parts for t in p.topics], merged.summary)


def _chapter_chunks(
    segments: list[Segment], chapters: Sequence[Chapter], budget: float, parts: int
) -> list[list[str]]:
    """Split into `parts` parts, each within budget, ending as many as possible at chapters.

    Each chapter's blocks start at the chapter. Among the splits with the most cuts on
    chapter boundaries, the one closest to an even split wins. A cut that no boundary can
    take goes inside a chapter. When no split into `parts` fits, one more part is tried.
    """
    starts = sorted({c.start for c in chapters if c.start > 0})
    groups: list[list[Segment]] = [[] for _ in range(len(starts) + 1)]
    for seg in segments:
        groups[bisect.bisect_right(starts, seg.start)].append(seg)
    blocks: list[str] = []
    boundaries = set()
    for group in groups:
        if group:
            boundaries.add(len(blocks))
            blocks += render_blocks(group)
    # cum[i] is the cost of blocks[:i], so a cut before block i ends a part at cum[i].
    cum = list(itertools.accumulate((_tokens(b) + 1 for b in blocks), initial=0.0))
    cap = budget * 1.05
    for n in range(parts, len(blocks) + 1):
        # best[i] = (cuts off a chapter boundary, distance from the even cuts, previous cut)
        # for the best way to end the parts so far just before block i.
        best: dict[int, tuple[int, float, int]] = {0: (0, 0.0, -1)}
        trail = []
        for k in range(1, n + 1):
            ideal = cum[-1] * k / n
            ends = [len(blocks)] if k == n else range(1, len(blocks))
            step = {}
            for i in ends:
                options = [
                    (off + (i not in boundaries and k < n), dist + abs(cum[i] - ideal), j)
                    for j, (off, dist, _) in best.items()
                    if j < i and cum[i] - cum[j] <= cap
                ]
                if options:
                    step[i] = min(options)
            trail.append(step)
            best = step
        if len(blocks) in best:
            cuts = [len(blocks)]
            for step in reversed(trail):
                cuts.append(step[cuts[-1]][2])
            cuts.reverse()
            return [blocks[a:b] for a, b in zip(cuts, cuts[1:])]
    return [blocks]


def summarize(
    segments: list[Segment],
    title: str | None,
    settings: Settings,
    client: httpx.Client,
    on_progress: OnProgress = lambda update: None,
    saved_parts: Mapping[str, Summary] | None = None,
    on_part: Callable[[str, Summary], None] = lambda key, part: None,
    chapters: Sequence[Chapter] = (),
    on_snap: Callable[[int], None] = lambda moved: None,
) -> Summary:
    """Summarize `segments`, in parts when they don't fit one call.

    With `chapters`, parts end at chapter boundaries. Each part's raw answer goes to
    `on_part` under a key derived from its whole request, and a part whose key is in
    `saved_parts` is reused instead of asked again. `on_snap` gets the number of topic
    timestamps each request's answer had wrong.
    """
    saved_parts = saved_parts or {}
    budget = min(settings.num_ctx - RESERVED_TOKENS, CHUNK_TOKENS)
    chunks = _chunks(render_blocks(segments), budget)
    if chapters and len(chunks) > 1:
        chunks = _chapter_chunks(segments, chapters, budget, len(chunks))
    if len(chunks) == 1:
        on_progress(Progress(Step.SUMMARIZING))
        return _in_time_order(_snap(_whole(title, chunks[0], settings, client), chunks[0], on_snap))
    shape = SHAPES[settings.length]
    low, high = shape.part_topics
    per_part = min(high, max(low, math.ceil(shape.topics / len(chunks))))
    parts = []
    for i, chunk in enumerate(chunks, 1):
        on_progress(Progress(Step.SUMMARIZING, i, len(chunks)))
        body = _part_body(title, chunk, per_part, settings)
        key = _key(body)
        if (part := saved_parts.get(key)) is None:
            part = _send(body, settings, client)
            on_part(key, part)
        parts.append(_snap(part, chunk, on_snap))
    on_progress(Progress(Step.WRITING_SUMMARY))
    return _in_time_order(_merge(title, chunks, parts, settings, client))


def translate(summary: Summary, language: str, settings: Settings, client: httpx.Client) -> Summary:
    """Translate topics and summary, keeping each topic's timestamp untouched."""
    paragraphs = summary.summary.split("\n\n")
    count = len(summary.topics)
    schema = {
        "type": "object",
        "properties": {
            "topics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "explanation": {"type": "string"}},
                    "required": ["title", "explanation"],
                },
                "minItems": count,
                "maxItems": count,
            },
            "summary": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": len(paragraphs),
                "maxItems": len(paragraphs),
            },
        },
        "required": ["topics", "summary"],
    }
    source = {
        "topics": [{"title": t.title, "explanation": t.explanation} for t in summary.topics],
        "summary": paragraphs,
    }
    system = (
        f"You are a translator. Reply only with JSON matching the schema, written entirely in "
        f"{language}. Translate every topic title, every explanation and every paragraph. "
        "Never copy text in the original language. Keep the same order and meaning, and do "
        "not add, merge or drop anything."
    )
    origin = f" from {summary.language}" if summary.language else ""
    prompt = (
        f"Translate this video summary{origin} into {language}.\n\n"
        + json.dumps(source, ensure_ascii=False, indent=1)
    )
    translated = _chat(prompt, schema, settings, client, system)
    if len(translated.topics) != count:
        raise SummaryError(
            f"The model returned {len(translated.topics)} topics instead of {count} while translating."
        )
    topics = [
        Topic(new.title, new.explanation, old.start)
        for old, new in zip(summary.topics, translated.topics)
    ]
    return dataclasses.replace(summary, topics=topics, summary=translated.summary, language=language)


MAX_QUESTION_CHARS = 500

_ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "array",
            "items": {
                "type": "object",
                # A cap, because without one a small model may answer by translating
                # whole stretches of the transcript.
                "properties": {
                    "start": {"type": "string"},
                    "text": {"type": "string", "maxLength": 500},
                },
                "required": ["start", "text"],
            },
            "minItems": 1,
            "maxItems": 4,
        },
    },
    "required": ["answer"],
}

_ANSWER_SYSTEM = (
    "You answer questions about a YouTube video using only its transcript. Reply only with "
    "JSON matching the schema: the answer is a list of 1 to 4 paragraphs of one to three "
    "sentences, each about one moment of the video. Each paragraph's start is the bracketed timestamp of that "
    "moment, copied exactly from the transcript. Never invent a timestamp. Write the text in "
    "your own words, not quoted from the transcript. If the transcript "
    "does not answer the question, reply with one paragraph that says so, with an empty "
    "start. Answer in the language the question is written in."
)


_COMBINE_SYSTEM = (
    "You combine notes from different parts of a YouTube video into one answer to a "
    "question. Reply only with JSON matching the schema: the answer is a list of 1 to 4 "
    "paragraphs of one to three sentences, in time order, each about one moment of the "
    "video. Each paragraph's start is the bracketed timestamp of that moment, copied exactly "
    "from the notes. Use only what the notes say, and drop repeats. Leave out notes that "
    "say their part does not cover the question or that do not answer it. If no note "
    "answers the question, reply with one paragraph that says the video does not cover "
    "it, with an empty start. Answer in the language the question is written in."
)

Paragraph = tuple[str, str]  # (timestamp or "" when it cites no moment, text)


def _ask(prompt: str, system: str, settings: Settings, client: httpx.Client) -> list[Paragraph]:
    data = _post_chat(_body(prompt, _ANSWER_SCHEMA, settings, system), settings, client)
    try:
        paragraphs = [(str(p["start"]).strip(" []"), str(p["text"]).strip()) for p in data["answer"]]
    except (KeyError, TypeError) as e:
        raise SummaryError(f"Unexpected Ollama response: {str(data)[:200]}") from e
    return [(start, text) for start, text in paragraphs if text]


def answer(
    question: str, segments: list[Segment], title: str | None, settings: Settings,
    client: httpx.Client,
) -> str:
    """Answer `question` from the transcript, asking each part when it does not fit one request.

    The parts' replies go to one more call that keeps only those that answer the question:
    a small model's own verdict on whether its part covers the question is unreliable.
    """
    blocks = render_blocks(segments)
    budget = settings.num_ctx - RESERVED_TOKENS
    if _tokens("\n".join(blocks)) <= budget:
        prompt = _transcript(title, blocks) + f"Question: {question}"
        paragraphs = _ask(prompt, _ANSWER_SYSTEM, settings, client)
    else:
        # _chunks may overshoot its target by 5%, which must still fit the context.
        notes = "\n".join(
            f"[{start}] {text}" if start else text
            for part in _chunks(blocks, budget / 1.05)
            for start, text in _ask(
                _transcript(title, part)
                + f"This is one part of a longer video, from {_span(part)}.\n\nQuestion: {question}",
                _ANSWER_SYSTEM, settings, client,
            )
        )
        prompt = (
            f"Video title: {title or 'unknown'}\n\nQuestion: {question}\n\n"
            f"Notes from each part of the video:\n{notes}"
        )
        paragraphs = _ask(prompt, _COMBINE_SYSTEM, settings, client)
    stamps = [_stamp(b) for b in blocks]
    return "\n\n".join(
        f"[{_snap_stamp(start, stamps)}] {text}" if start else text for start, text in paragraphs
    )


def new_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(None, connect=10))


class OllamaState(StrEnum):
    READY = "ready"
    MISSING = "missing"
    OFFLINE = "offline"


def ollama_state(settings: Settings, client: httpx.Client) -> OllamaState:
    try:
        resp = client.get(f"{settings.ollama_url}/api/tags", timeout=2)
        resp.raise_for_status()
        names = {m["name"] for m in resp.json()["models"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return OllamaState.OFFLINE
    pulled = settings.model in names or f"{settings.model}:latest" in names
    return OllamaState.READY if pulled else OllamaState.MISSING
