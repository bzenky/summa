<script lang="ts">
  import { cancelJob, type Job } from '../lib/api';

  let { job, onchange }: { job: Job; onchange?: () => void } = $props();

  let sending = $state(false);

  async function cancel() {
    sending = true;
    try {
      await cancelJob(job.id);
    } catch {
      // The job finished first; the refresh below shows how it ended.
    }
    onchange?.();
    sending = false;
  }

  const label = $derived(
    job.cancel_requested
      ? 'Cancelling'
      : job.status === 'queued'
        ? 'Waiting in the queue'
        : (job.progress ?? 'Starting'),
  );
</script>

<div class="progress">
  <p role="status">
    <span class="pulse" aria-hidden="true"></span>
    {label}
  </p>
  {#if !job.cancel_requested}
    <button type="button" onclick={cancel} disabled={sending}>Cancel</button>
  {/if}
</div>

<style>
  .progress {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    flex-wrap: wrap;
  }

  p {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin: 0;
    color: var(--busy);
    font-size: 0.9rem;
  }

  button {
    position: relative;
    z-index: 1;
    padding: 0.2rem 0.6rem;
    font-size: 0.85rem;
  }
</style>
