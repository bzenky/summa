import type { Job } from './api';

export function formatDuration(seconds: number | null): string {
  if (seconds == null) return '';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function timestampToSeconds(stamp: string | null): number | null {
  if (!stamp) return null;
  const parts = stamp.split(':').map(Number);
  if (parts.length < 2 || parts.length > 3 || parts.some(Number.isNaN)) return null;
  return parts.reduce((total, n) => total * 60 + n, 0);
}

export const thumbnail = (videoId: string) => `https://i.ytimg.com/vi/${videoId}/mqdefault.jpg`;

export const shownLanguage = (job: Job) => job.summary?.language ?? job.language;

export const jobTitle = (job: Job) => job.title ?? job.video_id;

export function searchText(job: Job): string {
  const topics = job.summary?.topics.flatMap((t) => [t.title, t.explanation]) ?? [];
  return [job.title, job.video_id, ...topics, job.summary?.summary].join('\n').toLowerCase();
}
