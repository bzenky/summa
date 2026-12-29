<script lang="ts">
  import { onMount } from 'svelte';
  import {
    ApiError,
    deleteJob,
    getJob,
    LENGTHS,
    requeueJob,
    type Job,
    type Length,
    type Requeue,
    type Source,
  } from '../lib/api';
  import { formatDate, formatDuration, jobTitle, shownLanguage, timestampToSeconds } from '../lib/format';
  import { copyMarkdown, copyRich, downloadMarkdown } from '../lib/export';
  import { isActiveStatus, startPolling, type Poller } from '../lib/poll';
  import { t } from '../lib/i18n';
  import { AUTO_LANGUAGE, languageLabel } from '../lib/languages';
  import Ask from './Ask.svelte';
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
  let targetLength = $state<Length | null>(null);
  let playhead = $state<number | null>(null);
  let copied = $state<'rich' | 'markdown' | 'failed' | null>(null);
  let copiedTimer: ReturnType<typeof setTimeout> | undefined;
  let poller: Poller | undefined;
  let editing = $state(false);
  let tab = $state<'summary' | 'ask'>('summary');
  // Mounted on first open and kept, so an answer still arrives after switching back.
  let askOpened = $state(false);
  let topicsScroller = $state<HTMLDivElement>();
  let topicItems = $state<HTMLLIElement[]>([]);
  // When the reader scrolls the topics by hand, stop following the video for a while.
  const FOLLOW_PAUSE_MS = 4000;
  let followPaused = $state(false);
  let resumeTimer: ReturnType<typeof setTimeout> | undefined;
  function pauseFollow() {
    followPaused = true;
    clearTimeout(resumeTimer);
    resumeTimer = setTimeout(() => (followPaused = false), FOLLOW_PAUSE_MS);
  }

  const active = $derived(job ? isActiveStatus(job.status) : false);
  const language = $derived(job ? shownLanguage(job) : null);
  // Changing only the language translates the current summary instead of redoing it.
  const canTranslate = $derived(
    job?.status === 'done' &&
      !!job.summary &&
      !!target &&
      target !== AUTO_LANGUAGE &&
      target !== language &&
      targetSource === job.summary.source &&
      targetLength === job.summary.length,
  );
  const starts = $derived(job?.summary?.topics.map((t) => timestampToSeconds(t.start)) ?? []);
  // The topic being played: the last one that starts at or before the playhead.
  const playing = $derived(
    playhead === null ? -1 : starts.findLastIndex((s) => s !== null && s <= playhead!),
  );

  // Scroll the playing topic to the top of the list each time it changes, and again
  // when a pause ends. Only where the topics scroll on their own (wide screens); on
  // phones the whole page scrolls and the reader owns it.
  $effect(() => {
    const box = topicsScroller;
    const item = topicItems[playing];
    if (!box || !item || followPaused) return;
    if (box.scrollHeight <= box.clientHeight) return;
    const top = box.scrollTop + item.getBoundingClientRect().top - box.getBoundingClientRect().top - 8;
    if (Math.abs(top - box.scrollTop) < 2) return;
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    box.scrollTo({ top, behavior: reduce ? 'auto' : 'smooth' });
  });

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
        targetLength ??= j.summary?.length ?? j.length;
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

  function show(next: 'summary' | 'ask') {
    tab = next;
    askOpened ||= next === 'ask';
  }

  function tabKeys(event: KeyboardEvent) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    show(tab === 'summary' ? 'ask' : 'summary');
    document.getElementById(`tab-${tab}`)?.focus();
  }

  const requeue = (changes?: Requeue) =>
    act(async () => {
      job = await requeueJob(job!.id, changes);
      await poller?.refresh();
    });

  const remove = () =>
    act(async () => {
      if (!confirm(t.video.confirmDelete)) return;
      await deleteJob(job!.id);
      poller?.stop();
      location.href = '/';
    });
</script>

{#if view === 'loading'}
  <p class="muted">{t.loading}</p>
{:else if view === 'not_found'}
  <h1>{t.video.notFound}</h1>
  <p class="muted">{t.video.maybeDeleted} <a href="/">{t.backToHistory}</a></p>
{:else if view === 'error'}
  <p class="error" role="alert">{message}</p>
  <p><a href="/">{t.backToHistory}</a></p>
{:else if job}
  <header class="title">
    <p class="back"><a href="/"><span class="arrow" aria-hidden="true">&larr;</span> {t.history}</a></p>
    <h1>{jobTitle(job)}</h1>
  </header>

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
          {#if job.summary?.source === 'audio'}<span>{t.video.fromAudio}</span>{/if}
          <span>{t.video.updated(formatDate(job.updated_at))}</span>
          <a href="https://youtu.be/{job.video_id}">{t.video.watchOnYouTube}</a>
          <button
            type="button"
            class="toggle"
            aria-expanded={editing}
            aria-controls="resummarize"
            onclick={() => (editing = !editing)}
          >
            {t.video.resummarizeMenu}
          </button>
        </p>

        {#if editing}
          <div id="resummarize" class="actions">
            <label for="target-language" class="muted">{t.video.summaryIn}</label>
            <LanguageSelect
              id="target-language"
              label={t.summaryLanguage}
              bind:value={target}
              extra={[language]}
              disabled={busy || active}
            />
            <select
              aria-label={t.transcriptSource}
              bind:value={targetSource}
              disabled={busy || active}
            >
              <option value="captions">{t.video.fromCaptions}</option>
              <option value="audio">{t.video.transcribeAudio}</option>
            </select>
            <select aria-label={t.summaryLength} bind:value={targetLength} disabled={busy || active}>
              {#each LENGTHS as value (value)}
                <option {value}>{t.lengths[value]}</option>
              {/each}
            </select>
            {#if canTranslate}
              <button
                type="button"
                class="primary"
                onclick={() => requeue({ language: target, translate: true })}
                disabled={busy || active}
              >
                {t.video.translate}
              </button>
            {/if}
            <button
              type="button"
              onclick={() => requeue({
                  language: target,
                  source: targetSource ?? undefined,
                  length: targetLength ?? undefined,
                })}
              disabled={busy || active || !target}
            >
              {canTranslate ? t.video.resummarizeFromScratch : t.video.resummarize}
            </button>
            <button type="button" class="danger quiet" onclick={remove} disabled={busy}>{t.delete}</button>
          </div>
          {#if canTranslate && !active}
            <p class="muted note">{t.video.translateNote}</p>
          {:else if targetSource === 'audio' && job.summary?.source !== 'audio' && !active}
            <p class="muted note">{t.audioNote}</p>
          {/if}
        {/if}
        {#if actionError}<p class="error" role="alert">{actionError}</p>{/if}
      </div>
    </div>

    {#if job.summary}
      <section class="panel topics-panel" aria-labelledby="topics-title">
        <h2 id="topics-title">{t.topics}</h2>
        <div
          class="scroll"
          bind:this={topicsScroller}
          onwheel={pauseFollow}
          ontouchmove={pauseFollow}
          onpointerdown={pauseFollow}
          onkeydown={pauseFollow}
        >
          <ol class="topics">
            {#each job.summary.topics as topic, i}
              {@const seconds = starts[i]}
              <li
                bind:this={topicItems[i]}
                class:playing={i === playing}
                aria-current={i === playing ? 'true' : undefined}
              >
                {#if seconds !== null}
                  <button
                    type="button"
                    class="stamp"
                    aria-label={t.playFrom(topic.start!)}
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
        </div>
      </section>
    {/if}

    <section class="panel read" aria-label={t.summary}>
      {#if job.summary}
        <div class="summary-head">
          <div class="tabs" role="tablist" aria-label={t.video.tabsLabel}>
            {#each [['summary', t.summary], ['ask', t.video.ask]] as const as [id, label]}
              <button
                type="button"
                role="tab"
                id="tab-{id}"
                aria-selected={tab === id}
                aria-controls="panel-{id}"
                tabindex={tab === id ? 0 : -1}
                onclick={() => show(id)}
                onkeydown={tabKeys}
              >
                {label}
              </button>
            {/each}
          </div>
          {#if tab === 'summary'}
            <div class="copy" role="group" aria-label={t.video.copyLabel}>
              <button type="button" onclick={() => copy('rich')}>
                {copied === 'rich' ? t.video.copied : t.video.copy}
              </button>
              <button type="button" onclick={() => copy('markdown')}>
                {copied === 'markdown' ? t.video.copied : t.video.copyMarkdown}
              </button>
              <button type="button" onclick={() => job?.summary && downloadMarkdown({ ...job, summary: job.summary })}>
                {t.video.download}
              </button>
            </div>
          {/if}
          <span class="sr-only" role="status">
            {copied === 'failed' ? t.video.copyFailedStatus : copied ? t.video.copiedStatus : ''}
          </span>
        </div>
      {/if}

      <div class="scroll">
        <div id="panel-summary" role="tabpanel" aria-labelledby="tab-summary" hidden={tab !== 'summary'}>
          {#if active}
            <div class="banner">
              <Progress {job} onchange={() => poller?.refresh()} />
              {#if job.summary}
                <p class="muted">
                  {job.task === 'translate' ? t.video.translatingPrevious : t.video.resummarizingPrevious}
                </p>
              {/if}
            </div>
          {/if}

          {#if job.status === 'no_captions' && job.source === 'audio'}
            <p class="notice">{t.video.noSpeech}</p>
          {:else if job.status === 'no_captions'}
            <div class="notice">
              <p>{t.video.noCaptions}</p>
              <p class="muted">{t.video.noCaptionsHelp}</p>
              <button type="button" onclick={() => requeue({ source: 'audio' })} disabled={busy}>
                {t.video.transcribeAudio}
              </button>
            </div>
          {:else if job.status === 'failed'}
            <div class="notice failed" role="alert">
              <p class="error">{job.error}</p>
              <button type="button" onclick={() => requeue()} disabled={busy}>{t.video.retry}</button>
            </div>
          {/if}

          {#if job.summary}
            {#if copied === 'failed'}<p class="error">{t.video.copyFailed}</p>{/if}
            {#each job.summary.summary.split(/\n{2,}/) as paragraph}
              <p class="paragraph">{paragraph}</p>
            {/each}
          {/if}
        </div>
        {#if askOpened && job.summary}
          <div id="panel-ask" role="tabpanel" aria-labelledby="tab-ask" hidden={tab !== 'ask'}>
            <Ask jobId={job.id} onseek={(seconds) => player?.seek(seconds)} />
          </div>
        {/if}
      </div>
    </section>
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

  .tabs {
    display: flex;
    gap: 1.25rem;
    margin-right: auto;
  }

  .tabs button {
    padding: 0.15rem 0;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    background: none;
    font-size: 1.1rem;
    font-weight: 700;
    color: var(--muted);
  }

  .tabs button:hover:not(:disabled) {
    background: none;
    color: var(--text);
  }

  .tabs button[aria-selected='true'] {
    color: var(--text);
    border-bottom-color: var(--accent);
  }

  .copy {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
  }

  .copy button {
    padding: 0.25rem 0.75rem;
    font-size: 0.85rem;
    min-width: 4.5rem;
    white-space: nowrap;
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

  .topics-panel h2 {
    margin: 0 0 0.75rem;
  }

  .read {
    margin-top: 2rem;
  }

  .scroll {
    scrollbar-width: thin;
    scrollbar-color: var(--border) transparent;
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

  .toggle {
    margin-left: auto;
    padding: 0.2rem 0.75rem;
    font-size: 0.85rem;
  }

  .toggle[aria-expanded='true'] {
    background: var(--surface-2);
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

  /* Wide screens: the page fits the window and never scrolls. The player and summary
     sit on the left, the topics on the right, and each text column scrolls on its own
     once it is taller than the space it has. */
  @media (min-width: 60rem) {
    .layout {
      flex: 1;
      min-height: 0;
      display: grid;
      /* The video column narrows on short windows so the summary under it keeps
         about 14rem of height. */
      grid-template-columns:
        minmax(0, clamp(28rem, calc((100dvh - 33rem) * 16 / 9), 58%))
        minmax(0, 1fr);
      grid-template-rows: auto minmax(0, 1fr);
      grid-template-areas:
        'watch topics'
        'read topics';
      column-gap: 2.5rem;
      align-items: start;
    }

    .watch {
      grid-area: watch;
    }

    .topics-panel {
      grid-area: topics;
    }

    .read {
      grid-area: read;
      margin-top: 0;
    }

    .panel {
      display: flex;
      flex-direction: column;
      max-height: 100%;
      min-height: 0;
    }

    .panel .scroll {
      min-height: 0;
      overflow-y: auto;
      overscroll-behavior: contain;
      /* Room for the highlighted topic, which reaches past the column edge. */
      margin: 0 -0.75rem;
      padding: 0 0.75rem;
    }

    .details {
      margin-bottom: 1.25rem;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .back .arrow,
    .topics li {
      transition: none;
    }
  }
</style>
