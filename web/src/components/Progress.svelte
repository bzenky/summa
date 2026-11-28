<script lang="ts">
  import type { Job } from '../lib/api';

  let { job }: { job: Job } = $props();
</script>

<p class="progress" role="status">
  <span class="pulse" aria-hidden="true"></span>
  {job.status === 'queued' ? 'Waiting in the queue' : (job.progress ?? 'Starting')}
</p>

<style>
  .progress {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin: 0;
    color: var(--busy);
    font-size: 0.9rem;
  }
</style>
