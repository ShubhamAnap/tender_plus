"use client";

import { createClient, type TokenOut } from "@tenderpulse/api-client";

/** In-memory access token (never in localStorage); the refresh token is an httpOnly cookie. */
let accessToken: string | null = null;
let refreshing: Promise<string | null> | null = null;
const listeners = new Set<() => void>();

export function setAccessToken(t: string | null) {
  accessToken = t;
}

export function onSessionExpired(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/**
 * Exchange the refresh cookie for an access token. Only a 401/403 means "signed out";
 * network errors and 5xx (e.g. a dropped keep-alive socket in the dev proxy) are retried.
 */
export async function refreshSession(attempt = 0): Promise<TokenOut | null> {
  let res: Response;
  try {
    res = await fetch("/api/auth/refresh", { method: "POST", credentials: "include" });
  } catch (e) {
    if (attempt < 2) return new Promise((r) => setTimeout(() => r(refreshSession(attempt + 1)), 300 * (attempt + 1)));
    throw e;
  }
  if (res.status >= 500 && attempt < 2) return new Promise((r) => setTimeout(() => r(refreshSession(attempt + 1)), 300 * (attempt + 1)));
  if (!res.ok) return null;
  const data = (await res.json()) as TokenOut;
  accessToken = data.access_token;
  return data;
}

export const api = createClient({
  baseUrl: "/api",
  getToken: () => accessToken,
  refresh: async () => {
    refreshing ??= refreshSession()
      .then((d) => d?.access_token ?? null)
      .finally(() => {
        refreshing = null;
      });
    return refreshing;
  },
  onUnauthorized: () => listeners.forEach((fn) => fn()),
});

/** Download a file endpoint (xlsx/zip/pdf) with auth. */
export async function download(path: string, query?: Parameters<typeof api.blob>[1]) {
  const { blob, filename } = await api.blob(path, query);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return filename;
}
