import json
from dataclasses import asdict, dataclass

import httpx

from summa.config import Settings
from summa.youtube import Segment

BLOCK_SECONDS = 30
CHARS_PER_TOKEN = 3.5
RESERVED_TOKENS = 3000


class OllamaUnavailable(Exception):
    pass


class SummaryError(Exception):
    pass


@dataclass(frozen=True)
class Topic:
    title: str
    explanation: str
    start: str | None


@dataclass(frozen=True)
class Summary:
    topics: list[Topic]
    summary: str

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
            return cls(topics, str(data["summary"]))
        except (ValueError, KeyError, TypeError) as e:
            raise SummaryError(f"Model returned an unusable summary: {e}") from e


SCHEMA = {
    "type": "object",
    "properties": {
        "topics": {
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
        },
        "summary": {"type": "string"},
    },
    "required": ["topics", "summary"],
}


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
    chunks: list[list[str]] = [[]]
    used = 0.0
    for block in blocks:
        cost = _tokens(block) + 1
        if chunks[-1] and used + cost > budget:
            chunks.append([])
            used = 0.0
        chunks[-1].append(block)
        used += cost
    return chunks


def _chat(prompt: str, system: str, settings: Settings, client: httpx.Client) -> Summary:
    options = {"num_ctx": settings.num_ctx, "temperature": 0.2}
    if settings.num_gpu is not None:
        options["num_gpu"] = settings.num_gpu
    body = {
        "model": settings.model,
        "stream": False,
        "keep_alive": "10m",
        "format": SCHEMA,
        "options": options,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
    }
    url = settings.ollama_url
    try:
        resp = client.post(f"{url}/api/chat", json=body)
    except httpx.TransportError as e:
        raise OllamaUnavailable(f"Ollama not reachable at {url}") from e
    if resp.status_code == 404:
        raise OllamaUnavailable(
            f"Model {settings.model!r} not found on Ollama. Run: ollama pull {settings.model}"
        )
    if resp.status_code >= 400:
        raise SummaryError(f"Ollama returned HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        content = resp.json()["message"]["content"]
    except (ValueError, KeyError, TypeError) as e:
        raise SummaryError(f"Unexpected Ollama response: {resp.text[:200]}") from e
    return Summary.from_json(content)


def _system(settings: Settings) -> str:
    return (
        "You summarize YouTube video transcripts. Reply only with JSON matching the schema. "
        "Each topic has a short title, a one-line explanation, and the start timestamp "
        "copied from the transcript in mm:ss or h:mm:ss form. "
        f"Write everything in {settings.language}."
    )


def _map(title: str | None, blocks: list[str], settings: Settings, client: httpx.Client) -> Summary:
    prompt = (
        f"Video title: {title or 'unknown'}\n\n"
        "Transcript (timestamp in brackets):\n" + "\n".join(blocks) + "\n\n"
        "List the key topics in order with timestamps, then write a short summary "
        "of a few paragraphs."
    )
    return _chat(prompt, _system(settings), settings, client)


def _reduce(title: str | None, parts: list[Summary], settings: Settings, client: httpx.Client) -> Summary:
    sections = "\n\n".join(
        f"Part {i}:\n"
        + "\n".join(f"- [{t.start}] {t.title}: {t.explanation}" for t in p.topics)
        + f"\nSummary: {p.summary}"
        for i, p in enumerate(parts, 1)
    )
    prompt = (
        f"Video title: {title or 'unknown'}\n\n"
        "These are summaries of consecutive parts of one video.\n\n"
        f"{sections}\n\n"
        "Merge them into 5 to 12 key topics in order, keeping the original timestamps, "
        "and one summary of at most 4 paragraphs."
    )
    return _chat(prompt, _system(settings), settings, client)


def summarize(
    segments: list[Segment], title: str | None, settings: Settings, client: httpx.Client
) -> Summary:
    blocks = render_blocks(segments)
    budget = settings.num_ctx - RESERVED_TOKENS
    if _tokens("\n".join(blocks)) <= budget:
        return _map(title, blocks, settings, client)
    parts = [_map(title, chunk, settings, client) for chunk in _chunks(blocks, budget)]
    return _reduce(title, parts, settings, client)


def new_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(None, connect=10))
