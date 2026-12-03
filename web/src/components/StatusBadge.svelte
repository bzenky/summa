<script lang="ts">
  import type { Status } from '../lib/api';
  import { t } from '../lib/i18n';

  let { status }: { status: Status } = $props();
</script>

<span class="badge {status}">{t.status[status]}</span>
