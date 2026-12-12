import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

# summarize keeps 3,000 tokens of the window for the answer and instructions and fills
# the rest with transcript. Below this, too little transcript fits to summarize well.
MIN_NUM_CTX = 4096


class Length(StrEnum):
    SHORT = "short"
    STANDARD = "standard"
    DETAILED = "detailed"


def _int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number, not {raw!r}.") from None


@dataclass(frozen=True)
class Settings:
    db_path: Path
    ollama_url: str
    model: str
    num_ctx: int
    language: str
    length: Length = Length.STANDARD
    num_gpu: int | None = None
    whisper_model: str = "small"
    ollama_timeout_s: int = 600
    cookies: Path | None = None
    # Fixed only by `summa eval`, so that unchanged input gives unchanged summaries.
    seed: int | None = None

    def __post_init__(self):
        if self.num_ctx < MIN_NUM_CTX:
            raise ValueError(f"SUMMA_NUM_CTX is {self.num_ctx}, but summa needs at least {MIN_NUM_CTX}.")

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            db_path=Path(env.get("SUMMA_DB", "~/.local/share/summa/summa.db")).expanduser(),
            ollama_url=env.get("SUMMA_OLLAMA_URL", "http://localhost:11434").rstrip("/"),
            model=env.get("SUMMA_MODEL", "qwen2.5:7b"),
            num_ctx=_int("SUMMA_NUM_CTX", 16384),
            language=env.get("SUMMA_LANGUAGE", "English"),
            num_gpu=_int("SUMMA_NUM_GPU", None),
            whisper_model=env.get("SUMMA_WHISPER_MODEL", "small"),
            ollama_timeout_s=_int("SUMMA_OLLAMA_TIMEOUT", 600),
            cookies=Path(env["SUMMA_COOKIES"]).expanduser() if env.get("SUMMA_COOKIES") else None,
        )
