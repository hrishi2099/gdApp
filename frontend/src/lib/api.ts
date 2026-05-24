import type { Tokens } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api";
const ACCESS_KEY = "gd_access";
const REFRESH_KEY = "gd_refresh";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export function getAccess(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem(ACCESS_KEY);
}
export function getRefresh(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem(REFRESH_KEY);
}
export function setTokens(t: Tokens): void {
  localStorage.setItem(ACCESS_KEY, t.access_token);
  localStorage.setItem(REFRESH_KEY, t.refresh_token);
}
export function clearTokens(): void {
  localStorage.removeItem(ACCESS_KEY);
  localStorage.removeItem(REFRESH_KEY);
}

async function tryRefresh(): Promise<boolean> {
  const refresh = getRefresh();
  if (!refresh) return false;
  const res = await fetch(`${API_BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!res.ok) {
    clearTokens();
    return false;
  }
  setTokens((await res.json()) as Tokens);
  return true;
}

async function detailOf(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) return data.detail.map((d: any) => d.msg).join(", ");
    return res.statusText;
  } catch {
    return res.statusText;
  }
}

interface Options {
  method?: string;
  body?: unknown;
  auth?: boolean; // default true
}

async function rawFetch(path: string, opts: Options, token?: string): Promise<Response> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  return fetch(`${API_BASE}${path}`, {
    method: opts.method || "GET",
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
}

export async function apiFetch<T>(path: string, opts: Options = {}): Promise<T> {
  const useAuth = opts.auth !== false;
  let res = await rawFetch(path, opts, useAuth ? getAccess() || undefined : undefined);

  if (res.status === 401 && useAuth && (await tryRefresh())) {
    res = await rawFetch(path, opts, getAccess() || undefined);
  }
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetch a protected binary asset (e.g. thumbnail) and return an object URL. */
export async function apiFetchObjectUrl(path: string): Promise<string> {
  let res = await rawFetch(path, {}, getAccess() || undefined);
  if (res.status === 401 && (await tryRefresh())) {
    res = await rawFetch(path, {}, getAccess() || undefined);
  }
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
