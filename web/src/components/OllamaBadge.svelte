<script lang="ts">
  import { onMount } from 'svelte';
  import { getStatus, type OllamaState } from '../lib/api';

  let status = $state<{ model: string; ollama: OllamaState } | null>(null);

  const hints: Record<OllamaState, (model: string) => string> = {
    ready: () => 'Ollama is running and has the model',
    missing: (model) => `The model is not pulled. Run: ollama pull ${model}`,
    offline: () => 'Ollama is not reachable. Is it running?',
  };

  const check = () =>
    getStatus().then(
      (s) => (status = s),
      () => (status = null),
    );

  onMount(() => {
    check();
    const onVisible = () => document.visibilityState === 'visible' && check();
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  });
</script>

{#if status}
  {@const hint = hints[status.ollama](status.model)}
  <span class="local {status.ollama}" title={hint}>
    <i aria-hidden="true"></i>local · {status.model}
    <span class="sr-only">. {hint}</span>
  </span>
{/if}

<style>
  .local {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    margin-left: auto;
    padding: 0.1rem 0.6rem;
    border: 1px solid var(--border);
    border-radius: 999px;
    color: var(--muted);
    font-size: 0.75rem;
    font-weight: 600;
    cursor: default;
  }

  i {
    width: 0.4rem;
    height: 0.4rem;
    border-radius: 50%;
  }

  .ready i {
    background: var(--ok);
  }

  .missing i {
    background: var(--warn);
  }

  .offline i {
    background: var(--bad);
  }

  .missing,
  .offline {
    color: var(--text);
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
</style>
