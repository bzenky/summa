# summa

Local, zero-cost YouTube summarizer. Give it a URL and get key topics with timestamps and a short summary. It uses captions from YouTube and a local Ollama model. Jobs run through a SQLite-backed queue, and every result is saved.

## Setup

```
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
ollama pull qwen2.5:7b
```

## Run

```
summa serve              # web page at http://127.0.0.1:8000
summa add URL...         # queue videos (the server's worker picks them up)
summa run URL            # summarize now, no server needed
summa list
summa show ID
```

The web page takes several URLs, one per line, and shows history with topics linked to the video at that time.

## Config

| Variable | Default |
| --- | --- |
| `SUMMA_DB` | `~/.local/share/summa/summa.db` |
| `SUMMA_OLLAMA_URL` | `http://localhost:11434` |
| `SUMMA_MODEL` | `qwen2.5:7b` |
| `SUMMA_NUM_CTX` | `16384` |
| `SUMMA_LANGUAGE` | `English` (language of the summary) |
| `SUMMA_NUM_GPU` | unset (Ollama decides). `0` runs on CPU only |

Transcripts over about 2,000 tokens (roughly 8 minutes of speech) are split into even parts. Each part contributes its own topics, so the topic list covers the whole video, and one last call writes the overall summary.

## Ollama on Windows, summa in WSL

Enable mirrored networking so `http://localhost:11434` in WSL reaches Windows Ollama. Add this to `C:\Users\<you>\.wslconfig`, then run `wsl --shutdown`:

```
[wsl2]
networkingMode=mirrored
```

If Ollama fails with `CUDA error: the provided PTX was compiled with an unsupported toolchain`, the NVIDIA driver is older than Ollama's CUDA build. Update the driver, or set `SUMMA_NUM_GPU=0` to run on CPU.

## Tests

```
pytest -q
```

Tests never call a real Ollama or YouTube.
