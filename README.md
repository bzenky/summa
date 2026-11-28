# summa

Summarize YouTube videos locally and for free. Paste a link, get timestamped key topics and a short summary. summa reads the captions and runs a model of your choice through [Ollama](https://ollama.com). No API key needed.

## Features

- Key topics in order, each with a timestamp. Click one to seek the embedded player.
- A short summary in the language you choose, or the video's own.
- A background queue (SQLite) that survives restarts, with live progress.
- A web UI with searchable history, and a CLI over the same database.
- Re-summarize a video after changing the model, prompts or language.

## Requirements

- Linux or WSL 2, with systemd user services
- Python 3.12+ and Node.js 22.23.4+
- [Ollama](https://ollama.com) with a model pulled. A GPU is optional.

## Setup

```
git clone https://github.com/bzenky/summa.git && cd summa
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
ollama pull MODEL                # e.g. qwen2.5:7b
./scripts/install-service.sh
```

The script builds the web UI, starts a systemd user service, and links `summa` into `~/.local/bin`. Open http://127.0.0.1:8000.

## Choose a model

Any model from the [Ollama library](https://ollama.com/library) works. Larger models give better topics; smaller ones are faster. Pick one that fits your GPU memory (or GPU + RAM) and is good in your summary language.

Set it with `systemctl --user edit summa`:

```
[Service]
Environment=SUMMA_MODEL=MODEL
```

Then `systemctl --user restart summa`. Re-summarize a video to compare models.

### What we use

| | |
| --- | --- |
| Model | `qwen2.5:7b` (Q4_K_M), `SUMMA_NUM_CTX=16384` |
| GPU | GTX 1050 Ti, 4 GB (model split across GPU and RAM) |
| CPU / RAM | Ryzen 7 5700G, 32 GB |
| System | summa in WSL 2, Ollama on Windows |

## Usage

```
systemctl --user restart summa   # apply code changes
journalctl --user -u summa -f    # follow logs
systemctl --user stop summa      # stop
```

Rerun `./scripts/install-service.sh` after changing the Node.js version.

CLI:

```
summa run URL       # summarize now and print
summa add URL...    # queue for the service
summa list          # list saved videos
summa show ID       # print a summary
```

`run` and `add` take `--lang LANGUAGE` (or `--lang auto` for the video's language).

## Configuration

Environment variables, set via `systemctl --user edit summa`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SUMMA_MODEL` | `qwen2.5:7b` | Ollama model |
| `SUMMA_OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `SUMMA_NUM_CTX` | `16384` | Context window in tokens |
| `SUMMA_NUM_GPU` | unset | GPU layers; `0` = CPU only |
| `SUMMA_LANGUAGE` | `English` | Default summary language |
| `SUMMA_DB` | `~/.local/share/summa/summa.db` | Database file |

## How it works

summa fetches metadata with `yt-dlp` and captions with `youtube-transcript-api`, groups captions into 30-second timestamped blocks, and sends them to the model. Long transcripts are split into parts, each giving its own topics, and a final call writes the summary. All calls use Ollama's structured JSON output.

## Limitations

- Captions only: no captions means no summary, and on-screen content is missed.
- YouTube often blocks cloud IPs, so run it on a home connection.
- YouTube only.

## Ollama on Windows with summa in WSL

Enable mirrored networking in `C:\Users\<you>\.wslconfig`, then run `wsl --shutdown`:

```
[wsl2]
networkingMode=mirrored
```

If Ollama fails with `the provided PTX was compiled with an unsupported toolchain`, update your NVIDIA driver or set `SUMMA_NUM_GPU=0`.

## Development

```
npm --prefix web run dev     # Astro + Svelte UI on :4321, proxies /api to :8000
npm --prefix web run check   # type check
pytest -q                    # tests never call Ollama or YouTube
```

## License

MIT. See [LICENSE](LICENSE).
