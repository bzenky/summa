<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiError, deleteJob, getJob, requeueJob, type Job, type Source } from '../lib/api';
  import { formatDate, formatDuration, jobTitle, shownLanguage, timestampToSeconds } from '../lib/format';
  import { copyMarkdown, copyRich } from '../lib/export';
  import { isActiveStatus, startPolling, type Poller } from '../lib/poll';
  import { languageLabel } from '../lib/languages';
  import LanguageSelect from './LanguageSelect.svelte';
  import Player from './Player.svelte';
  import Progress from './Progress.svelte';
  import StatusBadge from './StatusBadge.svelte';

  let job = $state<Job | null>(null);
  let view = $state<'loading' | 'ready' | 'not_found' | 'error'>('loading');
  let message = $state('');
  let actionError = $state('');
  let busy = $state(false);
  let player = $state<Player>();
  let target = $state('');
  let targetSource = $state<Source | null>(null);
  let playhead = $state<number | null>(null);
  let copied = $state<'rich' | 'markdown' | 'failed' | null>(null);
  let copiedTimer: ReturnType<typeof setTimeout> | undefined;
  let poller: Poller | undefined;

  const active = $derived(job ? isActiveStatus(job.status) : false);
  const language = $derived(job ? shownLanguage(job) : null);
  const starts = $derived(job?.summary?.topics.map((t) => timestampToSeconds(t.start)) ?? []);
  // The topic being played: the last one that starts at or before the playhead.
  const playing = $derived(
    playhead === null ? -1 : starts.findLastIndex((s) => s !== null && s <= playhead!),
  );

  onMount(() => {
    const id = Number(new URLSearchParams(location.search).get('id'));
    if (!Number.isInteger(id) || id < 1) {
      view = 'not_found';
      return;
    }
    poller = startPolling(
      () => getJob(id),
      (j) => isActiveStatus(j.status),
      (j) => {
        job = j;
        target ||= shownLanguage(j) ?? '';
        targetSource ??= j.summary?.source ?? j.source;
        view = 'ready';
      },
      (error) => {
        if (error instanceof ApiError && error.status === 404) {
          view = 'not_found';
          poller?.stop();
        } else if (view === 'loading') {
          view = 'error';
          message = error instanceof Error ? error.message : String(error);
        }
      },
    );
    return () => poller?.stop();
  });

  async function act(run: () => Promise<void>) {
    busy = true;
    actionError = '';
    try {
      await run();
    } catch (error) {
      actionError = error instanceof Error ? error.message : String(error);
    }
    busy = false;
  }

  async function copy(kind: 'rich' | 'markdown') {
    if (!job?.summary) return;
    const done = { ...job, summary: job.summary };
    try {
      await (kind === 'rich' ? copyRich(done) : copyMarkdown(done));
      copied = kind;
    } catch {
      copied = 'failed';
    }
    clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => (copied = null), 2000);
  }

  const requeue = (changes?: { language?: string; source?: Source }) =>
    act(async () => {
      job = await requeueJob(job!.id, changes);
      await poller?.refresh();
    });

  const remove = () =>
    act(async () => {
      if (!confirm('Delete this video and its summary?')) return;
      await deleteJob(job!.id);
      poller?.stop();
      location.href = '/';
    });
</script>

{#if view === 'loading'}
  <p class="muted">Loading</p>
{:else if view === 'not_found'}
  <h1>Video not found</h1>
  <p class="muted">It may have been deleted. <a href="/">Back to history</a></p>
{:else if view === 'error'}
  <p class="error" role="alert">{message}</p>
  <p><a href="/">Back to history</a></p>
{:else if job}
  <p class="back"><a href="/"><span class="arrow" aria-hidden="true">&larr;</span> History</a></p>
  <h1>{jobTitle(job)}</h1>

  <div class="layout">
    <div class="watch">
      <div class="player">
        <Player bind:this={player} videoId={job.video_id} ontime={(s) => (playhead = s)} />
      </div>

      <div class="details">
        <p class="meta muted">
          <StatusBadge status={job.status} />
          {#if job.duration_s != null}<span>{formatDuration(job.duration_s)}</span>{/if}
          {#if language}<span>{languageLabel(language)}</span>{/if}
          {#if job.model}<span>{job.model}</span>{/if}
          {#if job.summary?.source === 'audio'}<span>Transcribed from audio</span>{/if}
          <span>Updated {formatDate(job.updated_at)}</span>
          <a href="https://youtu.be/{job.video_id}">Watch on YouTube</a>
        </p>

        <div class="actions">
          <label for="target-language" class="muted">Summary in</label>
          <LanguageSelect
            id="target-language"
            label="Summary language"
            bind:value={target}
            extra={[language]}
            disabled={busy || active}
          />
          <select
            aria-label="Transcript source"
            bind:value={targetSource}
            disabled={busy || active}
          >
            <option value="captions">From captions</option>
            <option value="audio">Transcribe audio</option>
          </select>
          <button
            type="button"
            onclick={() => requeue({ language: target, source: targetSource ?? undefined })}
            disabled={busy || active || !target}
          >
            Re-summarize
          </button>
          <button type="button" class="danger quiet" onclick={remove} disabled={busy}>Delete</button>
        </div>
        {#if targetSource === 'audio' && job.summary?.source !== 'audio' && !active}
          <p class="muted note">
            Transcribes on this computer. Slower than captions, about 20 minutes per hour of video.
          </p>
        {/if}
        {#if actionError}<p class="error" role="alert">{actionError}</p>{/if}
      </div>
    </div>

    <div class="read">
      {#if active}
        <div class="banner">
          <Progress {job} onchange={() => poller?.refresh()} />
          {#if job.summary}<p class="muted">Re-summarizing. Showing the previous summary.</p>{/if}
        </div>
      {/if}

      {#if job.status === 'no_captions' && job.source === 'audio'}
        <p class="notice">No speech was found in the audio, so there is nothing to summarize.</p>
      {:else if job.status === 'no_captions'}
        <div class="notice">
          <p>This video has no captions on YouTube.</p>
          <p class="muted">
            summa can download the audio and transcribe it on this computer. This takes a few
            minutes per hour of video, and the transcript is less accurate than real captions.
          </p>
          <button type="button" onclick={() => requeue({ source: 'audio' })} disabled={busy}>
            Transcribe audio
          </button>
        </div>
      {:else if job.status === 'failed'}
        <div class="notice failed" role="alert">
          <p class="error">{job.error}</p>
          <button type="button" onclick={() => requeue()} disabled={busy}>Retry</button>
        </div>
      {/if}

      {#if job.summary}
        <div class="summary-head">
          <h2>Summary</h2>
          <div class="copy" role="group" aria-label="Copy summary">
            <button type="button" onclick={() => copy('rich')}>
              {copied === 'rich' ? 'Copied' : 'Copy'}
            </button>
            <button type="button" onclick={() => copy('markdown')}>
              {copied === 'markdown' ? 'Copied' : 'Copy as Markdown'}
            </button>
          </div>
          <span class="sr-only" role="status">
            {copied === 'failed' ? 'Could not copy' : copied ? 'Copied to the clipboard' : ''}
          </span>
        </div>
        {#if copied === 'failed'}<p class="error">Could not copy. The browser blocked clipboard access.</p>{/if}
        {#each job.summary.summary.split(/\n{2,}/) as paragraph}
          <p class="paragraph">{paragraph}</p>
        {/each}

        <h2>Topics</h2>
        <ol class="topics">
          {#each job.summary.topics as topic, i}
            {@const seconds = starts[i]}
            <li class:playing={i === playing} aria-current={i === playing ? 'true' : undefined}>
              {#if seconds !== null}
                <button
                  type="button"
                  class="stamp"
                  aria-label="Play from {topic.start}"
                  onclick={() => player?.seek(seconds)}
                >
                  {topic.start}
                </button>
              {:else}
                <span class="stamp muted">--:--</span>
              {/if}
              <div>
                <strong>{topic.title}</strong>
                <p>{topic.explanation}</p>
              </div>
            </li>
          {/each}
        </ol>
      {/if}
    </div>
  </div>
{/if}

<style>
  .back {
    margin: 0;
  }

  .back a {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.3rem 0.85rem 0.3rem 0.65rem;
    font-size: 0.9rem;
    color: var(--text);
    text-decoration: none;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 999px;
    transition:
      background-color 0.15s,
      border-color 0.15s;
  }

  .back a:hover {
    background: var(--surface-2);
    border-color: var(--muted);
  }

  .back .arrow {
    color: var(--muted);
    transition: transform 0.15s;
  }

  .back a:hover .arrow {
    transform: translateX(-3px);
  }

  .summary-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem 1rem;
    margin-bottom: 0.75rem;
  }

  .summary-head h2 {
    margin: 0;
    margin-right: auto;
  }

  .copy {
    display: flex;
    gap: 0.4rem;
  }

  .copy button {
    padding: 0.25rem 0.75rem;
    font-size: 0.85rem;
    min-width: 4.5rem;
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  h1 {
    font-size: 1.5rem;
    margin: 0.5rem 0 1rem;
  }

  h2:first-child {
    margin-top: 0;
  }

  .details {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    margin: 0.75rem 0 1.5rem;
  }

  .meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem 0.75rem;
    margin: 0;
    font-size: 0.9rem;
  }

  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.9rem;
  }

  .actions button {
    padding: 0.4rem 0.85rem;
  }

  .actions :global(select) {
    padding: 0.4rem 0.6rem;
  }

  .note {
    margin: 0.5rem 0 0;
    font-size: 0.9rem;
  }

  .quiet {
    margin-left: auto;
    border-color: transparent;
    background: transparent;
  }

  .details .error {
    margin: 0;
  }

  .banner,
  .notice {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.75rem 1rem;
    margin: 0 0 1.5rem;
  }

  .banner p,
  .notice p {
    margin: 0.25rem 0;
  }

  .paragraph {
    max-width: 42rem;
    margin: 0 0 1rem;
  }

  .topics {
    position: relative;
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }

  .topics::before {
    content: '';
    position: absolute;
    top: 0.75rem;
    bottom: 0.75rem;
    left: calc(4.25rem / 2 - 1px);
    width: 2px;
    background: var(--accent-bg);
  }

  .topics li {
    display: flex;
    gap: 1rem;
    align-items: flex-start;
    padding: 0.6rem 0.75rem;
    margin: 0 -0.75rem;
    border-radius: var(--radius);
    transition: background-color 0.2s;
  }

  .topics li.playing {
    background: var(--accent-bg);
  }

  .topics li > div {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    min-width: 0;
  }

  .topics strong {
    line-height: 1.35;
  }

  .topics p {
    margin: 0;
    color: var(--muted);
    font-size: 0.95rem;
    line-height: 1.55;
  }

  .stamp {
    position: relative;
    flex: none;
    background: var(--surface);
    min-width: 4.25rem;
    padding: 0.15rem 0.55rem;
    font: 0.8rem/1.2 var(--font-mono);
    font-variant-numeric: tabular-nums;
    text-align: center;
    color: var(--accent);
    border-radius: 999px;
  }

  .playing .stamp {
    background: var(--accent);
    border-color: var(--accent);
    color: var(--accent-text);
  }

  /* Narrow screens: the player stays pinned while the text scrolls under it,
     so a timestamp tap always lands on a visible player. */
  @media (max-width: 59.99rem) {
    .watch {
      display: contents;
    }

    .player {
      position: sticky;
      top: 0;
      z-index: 1;
      margin: 0 -1rem;
      padding: 0 1rem 0.5rem;
      background: var(--bg);
    }
  }

  /* Wide screens: player and details stay put on the left, reading on the right. */
  @media (min-width: 60rem) {
    .layout {
      display: grid;
      grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
      gap: 2.5rem;
      align-items: start;
    }

    .watch {
      position: sticky;
      top: 1rem;
    }

    .details {
      margin-bottom: 0;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .back .arrow,
    .topics li {
      transition: none;
    }
  }
</style>
