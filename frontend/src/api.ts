export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const _cache = new Map<string, { data: unknown; ts: number }>();
const _TTL_MS = 60_000;

export async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const res = await fetch(url, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: string };
      if (data.detail) msg = data.detail;
    } catch {
      // Abaikan error parsing JSON
    }
    throw new ApiError(msg, res.status);
  }

  const data = (await res.json()) as T;
  if (method === "GET") {
    _cache.set(url, { data, ts: Date.now() });
  } else {
    // Mutasi data (login/logout/create/delete) membersihkan cache agar tetap segar.
    _cache.clear();
  }
  return data;
}

export function apiCachePeek<T>(url: string): T | null {
  const hit = _cache.get(url);
  if (!hit || Date.now() - hit.ts > _TTL_MS) return null;
  return hit.data as T;
}
