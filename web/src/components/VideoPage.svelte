<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiError, deleteJob, getJob, requeueJob, type Job } from '../lib/api';
  import { formatDate, formatDuration, jobTitle, shownLanguage, timestampToSeconds } from '../lib/format';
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
  let poller: Poller | undefined;

  const active = $derived(job ? isActiveStatus(job.status) : false);
  const language = $derived(job ? shownLanguage(job) : null);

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

  const requeue = (language?: string) =>
    act(async () => {
      job = await requeueJob(job!.id, language);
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
  <p><a href="/">&larr; History</a></p>
  <h1>{jobTitle(job)}</h1>

  <Player bind:this={player} videoId={job.video_id} />

  <p class="meta muted">
    <StatusBadge status={job.status} />
    {#if job.duration_s != null}<span>{formatDuration(job.duration_s)}</span>{/if}
    {#if language}<span>{languageLabel(language)}</span>{/if}
    {#if job.model}<span>{job.model}</span>{/if}
    <span>Updated {formatDate(job.updated_at)}</span>
    <a href="https://youtu.be/{job.video_id}">Watch on YouTube</a>
  </p>

  <div class="actions">
    <button type="button" onclick={() => requeue(target)} disabled={busy || active || !target}>
      Re-summarize
    </button>
    <LanguageSelect
      id="target-language"
      label="Re-summarize in"
      bind:value={target}
      extra={[language]}
      disabled={busy || active}
    />
    <button type="button" class="danger" onclick={remove} disabled={busy}>Delete</button>
  </div>
  {#if actionError}<p class="error" role="alert">{actionError}</p>{/if}

  {#if active}
    <div class="banner">
      <Progress {job} />
      {#if job.summary}<p class="muted">Re-summarizing. Showing the previous summary.</p>{/if}
    </div>
  {/if}

  {#if job.status === 'no_captions'}
    <p class="notice">No captions available</p>
  {:else if job.status === 'failed'}
    <div class="notice failed" role="alert">
      <p class="error">{job.error}</p>
      <button type="button" onclick={() => requeue()} disabled={busy}>Retry</button>
    </div>
  {/if}

  {#if job.summary}
    <h2>Topics</h2>
    <ol class="topics">
      {#each job.summary.topics as topic}
        {@const seconds = timestampToSeconds(topic.start)}
        <li>
          {#if seconds !== null}
            <button type="button" class="stamp" onclick={() => player?.seek(seconds)}>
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

    <h2>Summary</h2>
    {#each job.summary.summary.split(/\n{2,}/) as paragraph}
      <p class="paragraph">{paragraph}</p>
    {/each}
  {/if}
{/if}

<style>
  h1 {
    font-size: 1.5rem;
    margin: 0.5rem 0 1rem;
  }

  .meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
    font-size: 0.9rem;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin: 0.5rem 0 1rem;
  }

  .banner,
  .notice {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 0.75rem 1rem;
    margin: 1rem 0;
  }

  .banner p,
  .notice p {
    margin: 0.25rem 0;
  }

  .topics {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 1.1rem;
  }

  .topics li {
    display: flex;
    gap: 1rem;
    align-items: center;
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
    flex: none;
    min-width: 4.25rem;
    padding: 0.2rem 0.55rem;
    font-size: 0.85rem;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
    text-align: center;
    color: var(--accent);
    border-radius: 999px;
  }

  .paragraph {
    max-width: 42rem;
  }
</style>
