<script lang="ts">
  import { onMount } from 'svelte';
  import {
    addJob,
    addPlaylist,
    getConfig,
    isPlaylistLink,
    LENGTHS,
    listJobs,
    type Job,
    type Length,
    type Source,
  } from '../lib/api';
  import { searchText } from '../lib/format';
  import { t } from '../lib/i18n';
  import { isActiveStatus, startPolling, type Poller } from '../lib/poll';
  import JobCard from './JobCard.svelte';
  import LanguageSelect from './LanguageSelect.svelte';

  type FilterKey = 'all' | 'active' | 'done' | 'no_captions' | 'failed';

  const filters: { key: FilterKey; label: string; matches: (job: Job) => boolean }[] = [
    { key: 'all', label: t.home.all, matches: () => true },
    { key: 'active', label: t.home.active, matches: (j) => isActiveStatus(j.status) },
    { key: 'done', label: t.status.done, matches: (j) => j.status === 'done' },
    { key: 'no_captions', label: t.status.no_captions, matches: (j) => j.status === 'no_captions' },
    { key: 'failed', label: t.status.failed, matches: (j) => j.status === 'failed' },
  ];

  let jobs = $state<Job[] | null>(null);
  let loadError = $state('');
  let query = $state('');
  let filter = $state<FilterKey>('all');
  let url = $state('');
  let adding = $state(false);
  let addError = $state('');
  let addNote = $state('');
  let language = $state('');
  let source = $state<Source>('captions');
  let length = $state<Length>('standard');
  let serverDefault = $state('');
  let poller: Poller | undefined;

  const LANGUAGE_KEY = 'summa.language';
  const LENGTH_KEY = 'summa.length';

  function stored(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  }

  function remember(key: string, value: string) {
    try {
      localStorage.setItem(key, value);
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
    language = stored(LANGUAGE_KEY) ?? '';
    const storedLength = stored(LENGTH_KEY);
    if (LENGTHS.includes(storedLength as Length)) length = storedLength as Length;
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
    const link = url.trim();
    if (!link || adding) return;
    adding = true;
    remember(LANGUAGE_KEY, language);
    remember(LENGTH_KEY, length);
    addNote = '';
    try {
      if (isPlaylistLink(link)) {
        addNote = t.home.playlistQueued(await addPlaylist(link, language, source, length));
      } else {
        await addJob(link, language, source, length);
      }
      url = '';
      addError = '';
    } catch (error) {
      addError = error instanceof Error ? error.message : String(error);
    }
    adding = false;
    await poller?.refresh();
  }
</script>

<form onsubmit={submit} class="add">
  <label for="url" class="muted">{t.home.pasteLink}</label>
  <input
    id="url"
    type="text"
    inputmode="url"
    autocomplete="off"
    placeholder="https://youtu.be/..."
    bind:value={url}
  />
  <div class="row">
    <LanguageSelect
      id="language"
      label={t.summaryLanguage}
      bind:value={language}
      extra={[serverDefault]}
    />
    <select id="source" aria-label={t.transcriptSource} bind:value={source}>
      <option value="captions">{t.home.fromCaptions}</option>
      <option value="audio">{t.home.transcribeAudio}</option>
    </select>
    <select id="length" aria-label={t.summaryLength} bind:value={length}>
      {#each LENGTHS as value (value)}
        <option {value}>{t.lengths[value]}</option>
      {/each}
    </select>
    <button class="primary" type="submit" disabled={adding || !language}>
      {adding ? t.home.adding : t.home.summarize}
    </button>
  </div>
  {#if source === 'audio'}
    <p class="muted note">{t.audioNote}</p>
  {/if}
  {#if addError}
    <p class="error note" role="alert">{addError}</p>
  {/if}
  {#if addNote}
    <p class="muted note" role="status">{addNote}</p>
  {/if}
</form>

<section aria-label={t.history}>
  <div class="tools">
    <input type="search" placeholder={t.home.search} aria-label={t.home.searchLabel} bind:value={query} />
    <div class="chips" role="group" aria-label={t.home.filterLabel}>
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
    <p class="muted">{t.loading}</p>
  {:else if !jobs.length}
    <p class="muted">{t.home.empty}</p>
  {:else if !visible.length}
    <p class="muted">{t.home.noMatch}</p>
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
    gap: 0.75rem;
    margin-bottom: 2rem;
  }

  .note {
    margin: 0;
    font-size: 0.9rem;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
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
