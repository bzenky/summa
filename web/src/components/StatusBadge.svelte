<script lang="ts">
  import type { Status } from '../lib/api';

  let { status }: { status: Status } = $props();

  const labels: Record<Status, string> = {
    queued: 'Queued',
    running: 'Running',
    done: 'Done',
    no_captions: 'No captions',
    failed: 'Failed',
  };
</script>

<span class="badge {status}">{labels[status]}</span>
