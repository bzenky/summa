# summa

summa summarizes YouTube videos on your own machine, at no cost. Paste a link and get the key topics, each with a timestamp, plus a short summary. It reads the video's captions and runs a local model through [Ollama](https://ollama.com), so no API key or paid service is involved.

It is built for getting through a backlog: queue several links, read the results later, and reopen any past summary from the history.

## Features

- Key topics in order, each with a one-line explanation and a timestamp from the captions.
- A summary of two to four short paragraphs.
- A background queue backed by SQLite. Jobs survive restarts.
- A web UI: paste several links at once, search and filter the history, and follow live progress ("Summarizing part 3 of 8").
- A page per video with an embedded player. Clicking a topic's timestamp seeks the player.
- Choose the summary language for each video, or let it follow the video's own language. Each video shows the language of its summary.
- Re-summarize a saved video after you change the model or prompts, or to read it in another language. The old summary stays visible until the new one is ready.
- A command-line interface for the same database.

## Requirements

- Linux or WSL 2. The background service needs systemd user services.
- Python 3.12 or later.
- Node.js 22.23.4 or later, to build the web UI.
- [Ollama](https://ollama.com) with a model pulled. The default is `qwen2.5:7b`.
- An NVIDIA GPU is optional. A 4 GB card runs a 7B model split across GPU and RAM, and the CPU alone also works, more slowly.

## Setup

```
git clone https://github.com/bzenky/summa.git && cd summa
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
ollama pull qwen2.5:7b
./scripts/install-service.sh
```

`install-service.sh` installs the web UI's dependencies, then installs and starts a systemd user service. The service builds the web UI and runs `summa serve`. The script also links `summa` into `~/.local/bin`, so the command works in any terminal without activating the virtual environment.

Open http://127.0.0.1:8000.

## Usage

The service starts with your session, restarts if it crashes, and rebuilds the web UI each time it starts.

```
systemctl --user restart summa         # apply code changes (Python or web)
journalctl --user -u summa -f          # follow the logs
systemctl --user stop summa            # stop until the next start
systemctl --user disable --now summa   # stop and do not start again
```

Rerun `./scripts/install-service.sh` after you change the Node.js version, because the service records the path to Node.js.

The command line uses the same database as the web UI:

```
summa run URL       # summarize one video now and print the result
summa add URL...    # queue videos for the service
summa list          # list saved videos
summa show ID       # print one saved summary
```

`summa run` and `summa add` take `--lang LANGUAGE`, for example `summa add --lang Spanish URL`. Use `--lang auto` to write the summary in the language of the video. Adding a saved video in another language queues it again with that language.

To run the server without the service, stop the service, build the web UI with `npm --prefix web install && npm --prefix web run build`, and run `summa serve`.

## Configuration

Set these environment variables. For the service, add them to its unit with `systemctl --user edit summa`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SUMMA_DB` | `~/.local/share/summa/summa.db` | Database file |
| `SUMMA_OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `SUMMA_MODEL` | `qwen2.5:7b` | Ollama model |
| `SUMMA_NUM_CTX` | `16384` | Context window, in tokens |
| `SUMMA_LANGUAGE` | `English` | Default language of the topics and summary. The web UI and `--lang` can override it per video |
| `SUMMA_NUM_GPU` | unset | Layers on the GPU. Unset lets Ollama decide. `0` runs on the CPU only |

## How it works

1. summa fetches the title and duration with `yt-dlp`, and the captions with `youtube-transcript-api`. It prefers manual captions to automatic ones.
2. It groups the captions into 30-second blocks, each with a timestamp.
3. A transcript under about 2,000 tokens (roughly 8 minutes of speech) goes to the model in one call.
4. A longer transcript is split into even parts. Each part gives its own topics, so the topic list covers the whole video. A last call writes the overall summary from the parts.

Every model call uses Ollama's structured output with a JSON schema, so the response always has the expected shape.

## Limitations

- summa uses captions only. A video with no captions shows "No captions available".
- YouTube often blocks requests from cloud and datacenter IP addresses. Run summa on a home connection.
- Slides, demos and code shown on screen are not in the captions, so they are not in the summary.
- Quality depends on the model. A 7B model is fast but can repeat itself. A larger model is slower and usually better.
- summa supports YouTube only.

## Ollama on Windows with summa in WSL

To let WSL reach Ollama running on Windows at `http://localhost:11434`, turn on mirrored networking. Add these lines to `C:\Users\<you>\.wslconfig`, then run `wsl --shutdown`:

```
[wsl2]
networkingMode=mirrored
```

If Ollama fails with `CUDA error: the provided PTX was compiled with an unsupported toolchain`, your NVIDIA driver is older than the CUDA version Ollama uses. Update the driver, or set `SUMMA_NUM_GPU=0` to run on the CPU.

## Development

The web UI is an Astro site with Svelte components, in `web/`. With the service running on port 8000:

```
npm --prefix web run dev     # live reload on :4321, forwards /api to :8000
npm --prefix web run check   # type check
pytest -q                    # Python tests; they never call Ollama or YouTube
```

## License

MIT. See [LICENSE](LICENSE).
