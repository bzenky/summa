<p align="center"><img src="web/public/favicon.svg" alt="" width="72" height="72"></p>

<h1 align="center">summa</h1>

<p align="center">Summarize YouTube videos locally and for free. Paste a link, get timestamped key topics and a short summary. summa reads the captions (or transcribes the audio when there are none) and runs a model of your choice through <a href="https://ollama.com">Ollama</a>. No API key needed.</p>

<p align="center"><img src="docs/screenshot.png" alt="A summarized video in summa: the embedded player and summary on the left, timestamped topics on the right"></p>

## Features

- Key topics in order, each with a timestamp. Click one to seek the embedded player.
- A short summary in the language you choose, or the video's own.
- A background queue (SQLite) that survives restarts, with live progress.
- Paste a playlist link (`youtube.com/playlist?list=...`) to queue its videos, up to 25 per paste. Videos already in your history are skipped, so pasting the same link again queues the next ones or any you added to the playlist since. A video link that is also in a playlist (`watch?v=...&list=...`) queues only that video. Private playlists such as Watch Later need [cookies](#youtube-asks-to-sign-in).
- A web UI with searchable history, and a CLI over the same database.
- A header badge shows the model and whether Ollama is running and has it pulled.
- Re-summarize a video after changing the model, prompts or language. summa keeps each video's captions and audio transcript, so a re-summarize reads them from disk instead of YouTube, unless the new language has its own caption track.
- Ask a question about a video in the **Ask** tab. The model answers from the transcript and links each part of the answer to its moment in the video. Questions and answers are saved with the video. A long video is asked in parts and the answers are combined, so an answer about an hour-long video can take a few minutes.
- Translate a summary into another language without re-reading the video. Topics and timestamps stay the same.
- Copy a summary as formatted text or Markdown, or download it as a `.md` file whose timestamps link to YouTube.
- Cancel a video while it waits or runs. A cancelled re-summarize keeps the previous summary.
- No captions? Transcribe the audio on your CPU with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). The first run downloads the speech model.

## Setup

You need Python 3.12+, Node.js 22.23.4+ and [Ollama](https://ollama.com). A GPU is optional.

```
git clone https://github.com/bzenky/summa.git && cd summa
python3 -m venv .venv && .venv/bin/pip install -e .
ollama pull qwen2.5:7b
```

On Debian or Ubuntu, run `sudo apt install python3-venv` first if `python3 -m venv` fails.

Then start summa and open http://127.0.0.1:8000.

**Linux or WSL 2 with systemd.** Run it as a background service:

```
./scripts/install-service.sh
```

The script starts a systemd user service and links `summa` into `~/.local/bin`.

**macOS, or Linux without systemd.** Run it in a terminal:

```
.venv/bin/summa serve
```

**Windows (PowerShell).** Run all the steps with Windows paths:

```
git clone https://github.com/bzenky/summa.git; cd summa
py -m venv .venv; .venv\Scripts\pip install -e .
ollama pull qwen2.5:7b
.venv\Scripts\summa serve
```

`summa serve` builds the web UI when it starts, and rebuilds it when you start it after pulling new code. The first start takes a minute. Without the service, summa runs while the terminal stays open; stop it with Ctrl+C.

## Choose a model

summa uses `qwen2.5:7b` by default. Any model from the [Ollama library](https://ollama.com/library) works. Larger models give better topics; smaller ones are faster. Pick one that fits your GPU memory (or GPU + RAM) and is good in your summary language, and `ollama pull` it.

With the systemd service, set it with `systemctl --user edit summa`:

```
[Service]
Environment=SUMMA_MODEL=MODEL
```

Then `systemctl --user restart summa`. Without systemd, set it in the shell before `summa serve`, for example `SUMMA_MODEL=MODEL .venv/bin/summa serve`. Re-summarize a video to compare models.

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

The installer also adds a daily timer that upgrades yt-dlp and youtube-transcript-api, since YouTube changes often and older versions stop working. It restarts summa only when a version changed, and a running job resumes after the restart. To run it now or see what it did:

```
systemctl --user start summa-update
journalctl --user -u summa-update
```

CLI:

```
summa run URL       # summarize now and print
summa add URL...    # queue videos or playlists for the service
summa list          # list saved videos
summa show ID       # print a summary
```

`run` and `add` take `--lang LANGUAGE` (or `--lang auto` for the video's language) and `--length short|standard|detailed`. Short is one paragraph and about 5 topics, Standard is 2 to 4 paragraphs and about 12 topics, and Detailed is 4 to 6 paragraphs with longer topic explanations. The web page has the same choice next to the language. Without the service, `summa` is not on your PATH, so use `.venv/bin/summa` (`.venv\Scripts\summa` on Windows).

### Compare changes with `summa eval`

Before and after changing the model, a prompt or `SUMMA_NUM_CTX`, run `summa eval` to summarize every video that has a saved transcript and score the results:

```
summa eval --label before          # run, then change something
summa eval --label after
summa eval --compare before after  # each score as before → after
```

| Column | Meaning |
|---|---|
| time | how long summarizing took |
| parts | requests a long video was split into |
| topics | topics in the summary |
| words | words in the summary and the topic explanations |
| snaps | topic timestamps the model got wrong, which summa moved onto the transcript |
| gap | the longest stretch of the video with no topic |
| chapters | for videos with chapters, how many got a topic of their own |

The transcripts come from summa's database, and each run is saved with its summaries in `evals/` next to it (`~/.local/share/summa/evals/`). Nothing goes to YouTube, except a one-time chapter lookup for videos summarized before summa stored chapters. A full run summarizes every saved video, so it can take a while. `--video ID` runs only some of them, `--length` summarizes at another length, and `--ignore-chapters` splits long videos evenly to measure what chapters change.

Each run asks Ollama with a fixed seed, so most of the difference between two runs comes from what you changed. Runs are still not perfectly repeatable, especially after Ollama restarts, so treat a change of one topic or one chapter on a single video as noise. A video your change can't affect shows how much noise there is.

`summa serve` listens on `127.0.0.1:8000`. It refuses requests sent from other websites, and requests that reach it under any name other than `localhost` or `127.0.0.1`. `--host 0.0.0.0` opens it to your network with **no authentication**: anyone who can reach the port can read, add, cancel and delete jobs.

## Configuration

Environment variables, set via `systemctl --user edit summa` or in the shell before `summa serve`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SUMMA_MODEL` | `qwen2.5:7b` | Ollama model |
| `SUMMA_OLLAMA_URL` | `http://localhost:11434` | Ollama server |
| `SUMMA_NUM_CTX` | `16384` | Context window in tokens, at least 4096. A request that does not fit fails with an error; Ollama would otherwise cut it silently |
| `SUMMA_NUM_GPU` | unset | GPU layers; `0` = CPU only |
| `SUMMA_OLLAMA_TIMEOUT` | `600` | Seconds to wait for each Ollama answer before the job fails |
| `SUMMA_WHISPER_MODEL` | `small` | Speech model for **Transcribe audio** |
| `SUMMA_LANGUAGE` | `English` | Default summary language |
| `SUMMA_COOKIES` | unset | Netscape `cookies.txt` for YouTube, used when YouTube asks to sign in |
| `SUMMA_DB` | `~/.local/share/summa/summa.db` | Database file (`%USERPROFILE%\.local\share\summa\summa.db` on Windows) |

## How it works

summa fetches metadata with `yt-dlp` and captions with `youtube-transcript-api`, groups captions into 30-second timestamped blocks, and sends them to the model. Long transcripts are split into parts, each giving its own topics, and a final call writes the summary. When the video has chapters, parts end where a chapter ends. All calls use Ollama's structured JSON output.

## Limitations

- summa reads only what is said, so it misses on-screen content.
- YouTube often blocks cloud IPs, so run it on a home connection. If it asks to sign in, see [YouTube asks to sign in](#youtube-asks-to-sign-in).
- YouTube only.

## YouTube asks to sign in

If jobs fail or lose their title and the log shows `Sign in to confirm you're not a bot` or `IpBlocked`, YouTube is blocking your IP. Export your YouTube cookies to a Netscape `cookies.txt` file, for example with a "cookies.txt" browser extension, and point summa at it:

```
[Service]
Environment=SUMMA_COOKIES=%h/.config/summa/cookies.txt
```

summa sends the cookies with captions, metadata and audio requests. Keep the file private, because it logs in as you. When the cookies expire, jobs fail with "YouTube is blocking requests from this machine": export them again. yt-dlp warns that heavy use can get the account flagged, so a spare Google account is the safer choice.

## Ollama on Windows with summa in WSL

Enable mirrored networking in `C:\Users\<you>\.wslconfig`, then run `wsl --shutdown`:

```
[wsl2]
networkingMode=mirrored
```

If Ollama fails with `the provided PTX was compiled with an unsupported toolchain`, update your NVIDIA driver or set `SUMMA_NUM_GPU=0`.

## Development

```
.venv/bin/pip install -e '.[dev]'
npm --prefix web run dev     # Astro + Svelte UI on :4321, proxies /api to :8000
npm --prefix web run check   # type check
.venv/bin/pytest -q          # tests never call Ollama or YouTube
```

## License

MIT. See [LICENSE](LICENSE).
