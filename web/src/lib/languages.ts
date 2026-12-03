import { t } from './i18n';

export interface LanguageOption {
  value: string;
  label: string;
}

export const AUTO_LANGUAGE = 'auto';

export const LANGUAGES: LanguageOption[] = [
  { value: AUTO_LANGUAGE, label: t.sameAsVideo },
  { value: 'English', label: 'English' },
  { value: 'Brazilian Portuguese', label: 'Português (Brasil)' },
  { value: 'European Portuguese', label: 'Português (Portugal)' },
  { value: 'Spanish', label: 'Español' },
  { value: 'French', label: 'Français' },
  { value: 'German', label: 'Deutsch' },
  { value: 'Italian', label: 'Italiano' },
  { value: 'Japanese', label: '日本語' },
  { value: 'Korean', label: '한국어' },
  { value: 'Simplified Chinese', label: '中文（简体）' },
];

export function languageOptions(...extra: (string | null | undefined)[]): LanguageOption[] {
  const unknown = extra.filter(
    (v, i): v is string => !!v && !LANGUAGES.some((l) => l.value === v) && extra.indexOf(v) === i,
  );
  return [...LANGUAGES, ...unknown.map((value) => ({ value, label: value }))];
}

export const languageLabel = (value: string) =>
  LANGUAGES.find((l) => l.value === value)?.label ?? value;
