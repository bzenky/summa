import { t } from './i18n';

export type Status = 'queued' | 'running' | 'done' | 'no_captions' | 'failed';

export type Source = 'captions' | 'audio';

export const LENGTHS = ['short', 'standard', 'detailed'] as const;
export type Length = (typeof LENGTHS)[number];

export type Task = 'summarize' | 'translate';

export type Step =
  | 'translating'
  | 'fetching_info'
  | 'fetching_captions'
  | 'downloading_audio'
  | 'loading_speech_model'
  | 'transcribing'
  | 'summarizing'
  | 'writing_summary';

/** `done` of `total` counts parts or percent within the step, when the step has them. */
export interface Progress {
  step: Step;
  done: number | null;
  total: number | null;
}

export interface Topic {
  title: string;
  explanation: string;
  start: string | null;
}

export interface Summary {
  topics: Topic[];
  summary: string;
  language: string | null;
  source: Source;
  video_language: string | null;
  length: Length;
}

export interface Job {
  id: number;
  video_id: string;
  url: string;
  title: string | null;
  duration_s: number | null;
  status: Status;
  error: string | null;
  progress: Progress | null;
  language: string | null;
  summary: Summary | null;
  model: string | null;
  source: Source;
  length: Length;
  task: Task;
  cancel_requested: boolean;
  created_at: string;
  updated_at: string;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, t.cannotReachServer);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === 'string' ? body.detail : res.statusText);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const listJobs = () => request<Job[]>('/jobs');

export const getJob = (id: number) => request<Job>(`/jobs/${id}`);

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
});

export const getConfig = () => request<{ default_language: string }>('/config');

export type OllamaState = 'ready' | 'missing' | 'offline';

export const getStatus = () => request<{ model: string; ollama: OllamaState }>('/status');

export const addJob = (url: string, language: string, source: Source, length: Length) =>
  request<Job>('/jobs', json({ url, language, source, length }));

export interface PlaylistResult {
  title: string | null;
  queued: number;
  skipped: number;
  remaining: number;
}

export const addPlaylist = (url: string, language: string, source: Source, length: Length) =>
  request<PlaylistResult>('/playlists', json({ url, language, source, length }));

/** A playlist page link. A video link that also names a playlist summarizes just that video. */
export function isPlaylistLink(link: string): boolean {
  try {
    const u = new URL(link.includes('://') ? link : `https://${link}`);
    return u.pathname.replace(/\/$/, '') === '/playlist' && u.searchParams.has('list');
  } catch {
    return false;
  }
}

export interface Requeue {
  language?: string;
  source?: Source;
  length?: Length;
  translate?: boolean;
}

export const requeueJob = (id: number, changes: Requeue = {}) =>
  request<Job>(`/jobs/${id}/requeue`, json(changes));

export const cancelJob = (id: number) => request<Job>(`/jobs/${id}/cancel`, { method: 'POST' });

export const deleteJob = (id: number) => request<void>(`/jobs/${id}`, { method: 'DELETE' });

export interface Question {
  id: number;
  job_id: number;
  question: string;
  answer: string;
  model: string;
  created_at: string;
}

export const listQuestions = (jobId: number) =>
  request<{ questions: Question[] }>(`/jobs/${jobId}/questions`);

export const askQuestion = (jobId: number, question: string) =>
  request<Question>(`/jobs/${jobId}/questions`, json({ question }));

export const deleteQuestion = (jobId: number, id: number) =>
  request<void>(`/jobs/${jobId}/questions/${id}`, { method: 'DELETE' });
