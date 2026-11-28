export type Status = 'queued' | 'running' | 'done' | 'no_captions' | 'failed';

export interface Topic {
  title: string;
  explanation: string;
  start: string | null;
}

export interface Summary {
  topics: Topic[];
  summary: string;
}

export interface Job {
  id: number;
  video_id: string;
  url: string;
  title: string | null;
  duration_s: number | null;
  status: Status;
  error: string | null;
  progress: string | null;
  summary: Summary | null;
  model: string | null;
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
    throw new ApiError(0, 'Cannot reach the summa server');
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, typeof body?.detail === 'string' ? body.detail : res.statusText);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const listJobs = () => request<Job[]>('/jobs');

export const getJob = (id: number) => request<Job>(`/jobs/${id}`);

export const addJob = (url: string) =>
  request<Job>('/jobs', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ url }),
  });

export const requeueJob = (id: number) => request<Job>(`/jobs/${id}/requeue`, { method: 'POST' });

export const deleteJob = (id: number) => request<void>(`/jobs/${id}`, { method: 'DELETE' });
