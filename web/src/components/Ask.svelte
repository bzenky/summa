<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiError, askQuestion, deleteQuestion, listQuestions, type Question } from '../lib/api';
  import { formatDate, timestampToSeconds } from '../lib/format';

  let { jobId, onseek }: { jobId: number; onseek: (seconds: number) => void } = $props();

  let questions = $state<Question[]>([]);
  let fits = $state<boolean | null>(null);
  let loaded = $state(false);
  let draft = $state('');
  let pending = $state<string | null>(null);
  let error = $state('');

  const CITED = /\[(\d{1,2}(?::\d{2}){1,2})\]/;

  onMount(async () => {
    try {
      ({ questions, fits } = await listQuestions(jobId));
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
    loaded = true;
  });

  async function ask(event: SubmitEvent) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || pending) return;
    pending = question;
    error = '';
    try {
      questions = [await askQuestion(jobId, question), ...questions];
      draft = '';
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) fits = false;
      else error = e instanceof Error ? e.message : String(e);
    }
    pending = null;
  }

  async function remove(question: Question) {
    error = '';
    try {
      await deleteQuestion(jobId, question.id);
      questions = questions.filter((q) => q.id !== question.id);
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  }
</script>

{#if fits === false}
  <p class="muted">
    This video is too long to ask about yet: its transcript does not fit the model's context.
  </p>
{:else if loaded}
  <form onsubmit={ask}>
    <input
      type="text"
      maxlength="500"
      placeholder="Ask about this video"
      aria-label="Your question"
      bind:value={draft}
      disabled={pending !== null}
    />
    <button type="submit" class="primary" disabled={pending !== null || !draft.trim()}>Ask</button>
  </form>
{/if}

{#if error}<p class="error" role="alert">{error}</p>{/if}

<ol class="answers" aria-live="polite">
  {#if pending}
    <li>
      <strong>{pending}</strong>
      <p class="muted">Thinking… this can take a minute.</p>
    </li>
  {/if}
  {#each questions as q (q.id)}
    <li>
      <strong>{q.question}</strong>
      {#each q.answer.split(/\n{2,}/) as paragraph}
        <p>
          {#each paragraph.split(CITED) as piece, i}
            {@const seconds = i % 2 ? timestampToSeconds(piece) : null}
            {#if seconds !== null}
              <button type="button" class="stamp" aria-label="Play from {piece}" onclick={() => onseek(seconds)}>
                {piece}
              </button>
            {:else}
              {piece}
            {/if}
          {/each}
        </p>
      {/each}
      <div class="foot muted">
        <span>{q.model} · {formatDate(q.created_at)}</span>
        <button type="button" class="link" onclick={() => remove(q)}>Delete</button>
      </div>
    </li>
  {/each}
</ol>

<style>
  form {
    display: flex;
    gap: 0.5rem;
    max-width: 42rem;
    /* The panel scrolls, so without room above it clips the input's focus ring. */
    margin-top: 0.3rem;
  }

  form input {
    flex: 1;
    min-width: 0;
  }

  .answers {
    list-style: none;
    padding: 0;
    margin: 1.25rem 0 0;
    max-width: 42rem;
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }

  .answers p {
    margin: 0.4rem 0 0;
  }

  .stamp {
    padding: 0 0.4rem;
    font: 0.8rem/1.4 var(--font-mono);
    font-variant-numeric: tabular-nums;
    color: var(--accent);
    border-radius: 999px;
    vertical-align: baseline;
  }

  .foot {
    display: flex;
    align-items: baseline;
    gap: 0.75rem;
    margin-top: 0.4rem;
    font-size: 0.85rem;
  }

  .link {
    padding: 0;
    border: none;
    background: none;
    color: inherit;
    font-size: inherit;
    text-decoration: underline;
  }

  .link:hover:not(:disabled) {
    background: none;
    color: var(--bad);
  }
</style>
