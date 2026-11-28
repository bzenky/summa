<script lang="ts">
  import { languageOptions } from '../lib/languages';

  let {
    id,
    label,
    value = $bindable(),
    extra = [],
    disabled = false,
  }: {
    id: string;
    label: string;
    value: string;
    extra?: (string | null | undefined)[];
    disabled?: boolean;
  } = $props();

  const options = $derived(languageOptions(value, ...extra));
</script>

<select {id} aria-label={label} bind:value {disabled}>
  {#each options as option}
    <option value={option.value}>{option.label}</option>
  {/each}
</select>
