export interface Project { id: string; name: string; created: number }
export interface Document { id: string; name: string; state: string; characters: number; error: string | null; revision: number; text?: string }
export interface Job {
  id: string; kind: 'extract' | 'train' | 'generate'; status: string;
  progress: number; message: string; error: string | null; cancel: number;
  created: number; updated: number;
  result: { text?: string; model_id?: string; base_model?: string; final_loss?: number; steps?: number } | null;
}
export interface Session { models: string[]; worker_online: boolean }
export interface Metric { step: number; loss: number }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, { credentials: 'same-origin', ...init });
  if (!response.ok) {
    const text = await response.text();
    let message = text || `Request failed (${response.status})`;
    try {
      const body = JSON.parse(text);
      message = typeof body.detail === 'string' ? body.detail : 'Please check the entered values.';
    } catch { /* A proxy may return plain text. */ }
    throw new ApiError(response.status, message);
  }
  return response.json() as Promise<T>;
}

export function json(method: string, body?: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) };
}
