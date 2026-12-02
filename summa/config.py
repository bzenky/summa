import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    ollama_url: str
    model: str
    num_ctx: int
    language: str
    num_gpu: int | None = None
    whisper_model: str = "small"
    ollama_timeout_s: int = 600
    cookies: Path | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            db_path=Path(env.get("SUMMA_DB", "~/.local/share/summa/summa.db")).expanduser(),
            ollama_url=env.get("SUMMA_OLLAMA_URL", "http://localhost:11434").rstrip("/"),
            model=env.get("SUMMA_MODEL", "qwen2.5:7b"),
            num_ctx=int(env.get("SUMMA_NUM_CTX", "16384")),
            language=env.get("SUMMA_LANGUAGE", "English"),
            num_gpu=int(env["SUMMA_NUM_GPU"]) if env.get("SUMMA_NUM_GPU") else None,
            whisper_model=env.get("SUMMA_WHISPER_MODEL", "small"),
            ollama_timeout_s=int(env.get("SUMMA_OLLAMA_TIMEOUT", "600")),
            cookies=Path(env["SUMMA_COOKIES"]).expanduser() if env.get("SUMMA_COOKIES") else None,
        )
