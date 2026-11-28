<script lang="ts">
  import { onMount } from 'svelte';
  import { addJob, getConfig, listJobs, type Job, type Source } from '../lib/api';
  import { searchText } from '../lib/format';
  import { isActiveStatus, startPolling, type Poller } from '../lib/poll';
  import JobCard from './JobCard.svelte';
  import LanguageSelect from './LanguageSelect.svelte';

  type FilterKey = 'all' | 'active' | 'done' | 'no_captions' | 'failed';

  const filters: { key: FilterKey; label: string; matches: (job: Job) => boolean }[] = [
    { key: 'all', label: 'All', matches: () => true },
    { key: 'active', label: 'Active', matches: (j) => isActiveStatus(j.status) },
    { key: 'done', label: 'Done', matches: (j) => j.status === 'done' },
    { key: 'no_captions', label: 'No captions', matches: (j) => j.status === 'no_captions' },
    { key: 'failed', label: 'Failed', matches: (j) => j.status === 'failed' },
  ];

  let jobs = $state<Job[] | null>(null);
  let loadError = $state('');
  let query = $state('');
  let filter = $state<FilterKey>('all');
  let urls = $state('');
  let adding = $state(false);
  let urlErrors = $state<{ url: string; message: string }[]>([]);
  let language = $state('');
  let source = $state<Source>('captions');
  let serverDefault = $state('');
  let poller: Poller | undefined;

  const LANGUAGE_KEY = 'summa.language';

  function storedLanguage(): string | null {
    try {
      return localStorage.getItem(LANGUAGE_KEY);
    } catch {
      return null;
    }
  }

  function rememberLanguage(value: string) {
    try {
      localStorage.setItem(LANGUAGE_KEY, value);
    } catch {}
  }

  const indexed = $derived((jobs ?? []).map((job) => ({ job, text: searchText(job) })));
  const needle = $derived(query.trim().toLowerCase());
  const searched = $derived(indexed.filter((e) => e.text.includes(needle)).map((e) => e.job));
  const counts = $derived(
    Object.fromEntries(filters.map((f) => [f.key, searched.filter(f.matches).length])),
  );
  const visible = $derived(searched.filter(filters.find((f) => f.key === filter)!.matches));

  onMount(() => {
    language = storedLanguage() ?? '';
    getConfig().then(
      (config) => {
        serverDefault = config.default_language;
        language ||= config.default_language;
      },
      () => (language ||= 'English'),
    );
    poller = startPolling(
      listJobs,
      (all) => all.some((j) => isActiveStatus(j.status)),
      (all) => {
        jobs = all;
        loadError = '';
      },
      (error) => (loadError = error instanceof Error ? error.message : String(error)),
    );
    return () => poller?.stop();
  });

  async function submit(event: Event) {
    event.preventDefault();
    const lines = urls
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    if (!lines.length || adding) return;
    adding = true;
    rememberLanguage(language);
    const failed: { url: string; message: string }[] = [];
    for (const url of lines) {
      try {
        await addJob(url, language, source);
      } catch (error) {
        failed.push({ url, message: error instanceof Error ? error.message : String(error) });
      }
    }
    urlErrors = failed;
    urls = failed.map((f) => f.url).join('\n');
    adding = false;
    await poller?.refresh();
  }

  function onKeydown(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) submit(event);
  }
</script>

<form onsubmit={submit} class="add">
  <label for="urls" class="muted">Paste YouTube links, one per line</label>
  <textarea
    id="urls"
    rows="3"
    placeholder="https://youtu.be/..."
    bind:value={urls}
    onkeydown={onKeydown}
  ></textarea>
  <div class="row">
    <LanguageSelect
      id="language"
      label="Summary language"
      bind:value={language}
      extra={[serverDefault]}
    />
    <select id="source" aria-label="Transcript source" bind:value={source}>
      <option value="captions">From YouTube captions</option>
      <option value="audio">Transcribe the audio</option>
    </select>
    <button class="primary" type="submit" disabled={adding || !language}>
      {adding ? 'Adding' : 'Summarize'}
    </button>
    <span class="muted hint">Enter to submit, Shift+Enter for a new line</span>
  </div>
  {#if source === 'audio'}
    <p class="muted note">
      Transcribes on this computer. Slower than captions, about 20 minutes per hour of video.
    </p>
  {/if}
  {#if urlErrors.length}
    <ul class="errors" role="alert">
      {#each urlErrors as e}
        <li class="error"><code>{e.url}</code> {e.message}</li>
      {/each}
    </ul>
  {/if}
</form>

<section aria-label="History">
  <div class="tools">
    <input type="search" placeholder="Search titles, topics and summaries" aria-label="Search history" bind:value={query} />
    <div class="chips" role="group" aria-label="Filter by status">
      {#each filters.filter((f) => f.key === 'all' || f.key === filter || counts[f.key]) as f}
        <button
          type="button"
          class="chip"
          class:on={filter === f.key}
          aria-pressed={filter === f.key}
          onclick={() => (filter = f.key)}
        >
          {f.label} <span class="count">{counts[f.key]}</span>
        </button>
      {/each}
    </div>
  </div>

  {#if loadError}
    <p class="error" role="alert">{loadError}</p>
  {:else if jobs === null}
    <p class="muted">Loading</p>
  {:else if !jobs.length}
    <p class="muted">Nothing here yet. Paste a link above.</p>
  {:else if !visible.length}
    <p class="muted">No videos match.</p>
  {/if}

  <ul class="list">
    {#each visible as job (job.id)}
      <JobCard {job} onchange={() => poller?.refresh()} />
    {/each}
  </ul>
</section>

<style>
  .add {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    margin-bottom: 2rem;
  }

  textarea {
    resize: vertical;
  }

  .note {
    margin: 0.5rem 0 0;
    font-size: 0.9rem;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
  }

  .hint {
    font-size: 0.85rem;
  }

  /* Touch keyboards have no Shift+Enter. */
  @media (pointer: coarse), (max-width: 34rem) {
    .hint {
      display: none;
    }
  }

  .errors {
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: 0.9rem;
  }

  .tools {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    margin-bottom: 1rem;
  }

  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }

  .chip {
    padding: 0.25rem 0.8rem;
    border-radius: 999px;
    font-size: 0.9rem;
  }

  .chip.on {
    background: var(--accent);
    border-color: var(--accent);
    color: var(--accent-text);
  }

  .chip.on:hover:not(:disabled) {
    background: var(--accent);
  }

  .count {
    opacity: 0.75;
    margin-left: 0.2rem;
  }

  .list {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    margin: 0;
    padding: 0;
  }
</style>
