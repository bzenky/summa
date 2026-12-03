<script lang="ts">
  import { LOCALE_NAMES, chooseLocale, locale, t, type Locale } from '../lib/i18n';

  const locales = Object.keys(LOCALE_NAMES) as Locale[];
</script>

<select
  aria-label={t.uiLanguage}
  value={locale}
  onchange={(e) => chooseLocale(e.currentTarget.value as Locale)}
>
  {#each locales as option}
    <option value={option} lang={option}>{LOCALE_NAMES[option]}</option>
  {/each}
</select>

<style>
  select {
    padding: 0.1rem 0.5rem;
    border-radius: 999px;
    color: var(--muted);
    font-size: 0.75rem;
    font-weight: 600;
  }

  select:hover {
    color: var(--text);
  }
</style>
