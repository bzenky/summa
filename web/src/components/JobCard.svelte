<script lang="ts">
  import type { Job } from '../lib/api';
  import { formatDate, formatDuration, jobTitle, shownLanguage, thumbnail } from '../lib/format';
  import { t } from '../lib/i18n';
  import { languageLabel } from '../lib/languages';
  import Progress from './Progress.svelte';
  import StatusBadge from './StatusBadge.svelte';

  let { job, onchange }: { job: Job; onchange?: () => void } = $props();

  const active = $derived(job.status === 'queued' || job.status === 'running');
  const language = $derived(shownLanguage(job));
  const preview = $derived(job.summary?.topics.slice(0, 3).map((t) => t.title) ?? []);
</script>

<li class="card">
  <img src={thumbnail(job.video_id)} alt="" width="160" height="90" loading="lazy" />
  <div class="body">
    <h3><a href="/video/?id={job.id}">{jobTitle(job)}</a></h3>
    <p class="meta muted">
      {#if job.status !== 'done'}<StatusBadge status={job.status} />{/if}
      {#if job.duration_s != null}<span>{formatDuration(job.duration_s)}</span>{/if}
      {#if language}<span>{languageLabel(language)}</span>{/if}
      <span>{formatDate(job.created_at)}</span>
    </p>
    {#if active}
      <Progress {job} {onchange} />
    {:else if job.status === 'failed'}
      <p class="error clip">{job.error}</p>
    {:else if job.status === 'no_captions'}
      <p class="muted">{job.source === 'audio' ? t.card.noSpeech : t.card.noCaptions}</p>
    {/if}
    {#if preview.length && !active}
      <ul class="preview">
        {#each preview as title}<li>{title}</li>{/each}
      </ul>
    {/if}
  </div>
</li>

<style>
  .card {
    display: flex;
    gap: 1rem;
    padding: 0.75rem;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    list-style: none;
    position: relative;
  }

  img {
    flex: none;
    align-self: center;
    width: 160px;
    height: 90px;
    object-fit: cover;
    border-radius: 6px;
    background: var(--surface-2);
  }

  .body {
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }

  h3 {
    margin: 0;
    font-size: 1rem;
    line-height: 1.3;
  }

  h3 a {
    color: var(--text);
    text-decoration: none;
  }

  /* The whole card is the click target. */
  h3 a::after {
    content: '';
    position: absolute;
    inset: 0;
  }

  .meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 0.6rem;
    margin: 0;
    font-size: 0.85rem;
  }

  p {
    margin: 0;
  }

  .clip {
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    font-size: 0.9rem;
  }

  .preview {
    margin: 0;
    padding: 0;
    color: var(--muted);
    font-size: 0.88rem;
  }

  .preview li {
    list-style: none;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .card:hover {
    border-color: var(--muted);
  }

  .card:has(a:focus-visible) {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }

  h3 a:focus-visible {
    outline: none;
  }

  @media (max-width: 34rem) {
    .card {
      gap: 0.75rem;
      padding: 0.6rem;
    }
    img {
      width: 96px;
      height: 54px;
    }
    .preview {
      display: none;
    }
  }
</style>
