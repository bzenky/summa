# summa

Summarize YouTube videos locally and for free. Paste a link, get timestamped key topics and a short summary. summa reads the captions (or transcribes the audio when there are none) and runs a model of your choice through [Ollama](https://ollama.com). No API key needed.

## Features

- Key topics in order, each with a timestamp. Click one to seek the embedded player.
- A short summary in the language you choose, or the video's own.
- A background queue (SQLite) that survives restarts, with live progress.
- A web UI with searchable history, and a CLI over the same database.
- A header badge shows the model and whether Ollama is running and has it pulled.
- Re-summarize a video after changing the model, prompts or language.
- Cancel a video while it waits or runs. A cancelled re-summarize keeps the previous summary.
- Choose **Transcribe the audio** when adding a video, or click **Transcribe audio** on one without captions, to transcribe it on your CPU with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). The first run downloads the speech model. Pick a different size with `SUMMA_WHISPER_MODEL` (default `small`).

## Requirements

- Linux, macOS or Windows. The background service needs Linux or WSL 2 with systemd; elsewhere, run summa by hand.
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

### Without systemd (macOS, Windows)

macOS:

```
git clone https://github.com/bzenky/summa.git && cd summa
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
npm --prefix web ci && npm --prefix web run build
ollama pull MODEL
SUMMA_MODEL=MODEL .venv/bin/summa serve
```

Windows (PowerShell):

```
git clone https://github.com/bzenky/summa.git; cd summa
py -m venv .venv; .venv\Scripts\pip install -e ".[dev]"
npm --prefix web ci; npm --prefix web run build
ollama pull MODEL
$env:SUMMA_MODEL = "MODEL"; .venv\Scripts\summa serve
```

Open http://127.0.0.1:8000. summa runs while the terminal stays open; stop it with Ctrl+C. Set the other [configuration](#configuration) variables the same way as `SUMMA_MODEL`. Run `npm --prefix web run build` again after you pull new code. The `summa` CLI is at `.venv/bin/summa` (`.venv\Scripts\summa` on Windows).

## Choose a model

Any model from the [Ollama library](https://ollama.com/library) works. Larger models give better topics; smaller ones are faster. Pick one that fits your GPU memory (or GPU + RAM) and is good in your summary language.

With the systemd service, set it with `systemctl --user edit summa`:

```
[Service]
Environment=SUMMA_MODEL=MODEL
```

Then `systemctl --user restart summa`. Without systemd, set `SUMMA_MODEL` before `summa serve`. Re-summarize a video to compare models.

### What we use

| | |
| --- | --- |
| Model | `qwen2.5:7b` (Q4_K_M), `SUMMA_NUM_CTX=16384` |
| GPU | GTX 1050 Ti, 4 GB (model split across GPU and RAM) |
| CPU / RAM | Ryzen 7 5700G, 32 GB |
| System | summa in WSL 2, Ollama on Windows |

## Usage

With the systemd service:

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

Environment variables, set via `systemctl --user edit summa` or in the shell before `summa serve`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SUMMA_MODEL` | `qwen2.5:7b` | Ollama model |
| `SUMMA_OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `SUMMA_NUM_CTX` | `16384` | Context window in tokens |
| `SUMMA_NUM_GPU` | unset | GPU layers; `0` = CPU only |
| `SUMMA_OLLAMA_TIMEOUT` | `600` | Seconds to wait for each Ollama answer before the job fails |
| `SUMMA_WHISPER_MODEL` | `small` | Speech model for **Transcribe audio** |
| `SUMMA_LANGUAGE` | `English` | Default summary language |
| `SUMMA_DB` | `~/.local/share/summa/summa.db` | Database file (`%USERPROFILE%\.local\share\summa\summa.db` on Windows) |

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
