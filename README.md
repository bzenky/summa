# summa

Local, zero-cost YouTube summarizer. Give it a URL and get key topics with timestamps and a short summary. It uses captions from YouTube and a local Ollama model. Jobs run through a SQLite-backed queue, and every result is saved.

## Setup

```
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
ollama pull qwen2.5:7b
npm --prefix web install && npm --prefix web run build
```

The web UI is an Astro + Svelte site in `web/`. `summa serve` serves the build from `web/dist`. Without a build, `/` shows a 503 page and the API still works. Restart `summa serve` after the first build.

## Run

Install summa as a background service once:

```
./scripts/install-service.sh
```

The web UI is then always at http://127.0.0.1:8000 while WSL runs. The service starts with WSL, restarts if it crashes, and rebuilds the web UI each time it starts. The script also links `summa` into `~/.local/bin`, so the command works in any terminal without activating the venv. Rerun the script after changing the Node version.

```
systemctl --user restart summa      # apply code changes (Python or web)
journalctl --user -u summa -f       # follow the logs
systemctl --user stop summa         # stop it until the next restart
systemctl --user disable --now summa  # stop it for good
```

Command-line use, against the same database:

```
summa run URL            # summarize now and print the result
summa add URL...         # queue videos for the service
summa list
summa show ID
```

To run the server by hand instead, stop the service and run `summa serve`.

### UI development

The service already serves the API on :8000.

```
npm --prefix web run dev       # hot reload on :4321, proxies /api to :8000
npm --prefix web run check     # type check
```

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

The web UI has no unit tests. `npm --prefix web run check` type-checks it.

Tests never call a real Ollama or YouTube.
