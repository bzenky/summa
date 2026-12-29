# Roadmap

What could come next for summa, grouped by kind. Sizes are rough: S is an afternoon, M a few days, L a week or more. Last reviewed on 2026-12-29 against `35bdc1c`.

## Done recently

- **Summary length.** Short, Standard or Detailed, chosen when adding a video or re-summarizing, and with `--length` in the CLI (`35bdc1c`).
- **Chapters split long videos.** Summary parts end at YouTube chapter boundaries (`98dff93`), and `summa eval` scores how many chapters get a topic (`18025e1`).
- **Playlists.** Pasting a playlist link queues its videos, 25 per paste (`cf6cb50`).

## Quick wins

### Settings in the web UI (M)

Model, context window, GPU use, Whisper model and default language can only be set with environment variables, read once at startup (`Settings.from_env` in `summa/config.py`). A settings panel would offer only what the machine has:

- **Model:** the models Ollama has pulled (`/api/tags`, already called for the header badge).
- **Context window:** capped at the chosen model's maximum (`/api/show`), with `MIN_NUM_CTX` (4096) as the floor.
- **GPU:** Auto or CPU only. Ollama's `/api/ps` shows afterwards whether the model ran on the GPU and how much VRAM it used.
- **Whisper model:** downloaded models marked as such; the others are downloaded on first use, after a warning with their size.
- **Language:** free choice, as now.

Settings would be saved in SQLite, with the environment variables as defaults. When Ollama is down, the panel shows the current value and how to start it. Pulling new models from the UI comes later.

Touches: `summa/config.py`, `summa/store.py`, `summa/app.py`, a new settings component in `web/src/components/`.

### Chapter titles as topic hints (S)

Chapters now decide where parts are cut, but their titles are not passed to the model. Giving it each part's chapter titles should make topic titles match the creator's own sections. Measure it with `summa eval --compare`.

Touches: `summa/summarize.py`.

### Save a summary as a file (S)

Markdown and rich copy to the clipboard already exist (`web/src/lib/export.ts`). Add a download as a `.md` file with timestamped YouTube links, ready to drop into an Obsidian vault.

Touches: `web/src/lib/export.ts`, `web/src/components/VideoPage.svelte`.

## Bigger features

### Channels (M)

Queue a channel's latest videos, building on `summa/playlists.py` and its per-paste cap.

### Ask across the library (L)

Ask works on one video. Searching all saved transcripts ("which video talked about X?") would turn the history into a knowledge base. It shares its retrieval step with "Ask only the relevant parts" below.

### On-screen content (L, opt-in)

summa reads only what is said (see Limitations in the README). Sampling frames and reading them with OCR or an Ollama vision model would catch slides and code.

### Sources beyond YouTube (M)

yt-dlp supports Vimeo, podcasts and more, and faster-whisper can transcribe local files. The YouTube-only parts are mostly link parsing, the caption path and the embedded player.

## Hardening

### Browser tests and a smaller VideoPage (M)

CI runs pytest and type checks, but the web UI has no tests. Add a few Playwright smoke tests for summarizing, Ask and playlists, and split `VideoPage.svelte` (about 700 lines) into smaller components.

## Performance

### Ask only the relevant parts of a long video (M)

On a video too long for one request, `answer()` in `summa/summarize.py` asks every part in turn, then makes one more call to combine the answers. Picking the relevant parts first, by embeddings (for example `nomic-embed-text` through Ollama) or by the saved timestamped topics, would bring most questions down to one call instead of N+1.

### Bigger summarize parts (S)

`CHUNK_TOKENS` caps parts at 2,000 tokens even with a 16k context, so an hour-long video takes six or more calls plus a merge. Letting parts fill the context (about 13k tokens) would cut that to one or two. The small cap may help topic quality with a 7B model, so compare with `summa eval --compare` first.

### Progress on Ask (S)

Show which part is being read ("part 3 of 6"), as summarizing already does, or stream the answer.

### Parallel part calls (M, opt-in, last)

Ollama must be started with `OLLAMA_NUM_PARALLEL`, each slot takes another context's worth of VRAM, and the gain on one consumer GPU is small.

## Decided against

- **Transcribe on the GPU.** Measured on 2026-12-12 with a GTX 1050 Ti and an 18-minute video: 1m46s on the GPU against 3m05s on the CPU, about 15% off the whole job. Whisper would share 4 GB of VRAM with Ollama and needs about 2 GB of CUDA libraries. Worth measuring again on different hardware.

## Suggested order

1. Settings in the web UI.
2. Ask only the relevant parts, and bigger summarize parts, together.
3. Chapter titles as topic hints.
