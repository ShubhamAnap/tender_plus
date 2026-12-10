/**
 * Typed TenderPulse API client shared by web and (Phase 7) mobile.
 * Types are generated from the FastAPI OpenAPI schema: `pnpm gen:api`.
 */
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type TenderListItem = Schemas["TenderListItem"];
export type TenderDetail = Schemas["TenderDetail"];
export type Facets = Schemas["Facets"];
export type UserOut = Schemas["UserOut"];
export type UserMini = Schemas["UserMini"];
export type TokenOut = Schemas["TokenOut"];
export type TrackingOut = Schemas["TrackingOut"];
export type TrackingCard = Schemas["TrackingCard"];
export type ProfileOut = Required<Schemas["ProfileOut"]>;
export type ProfileCreate = Required<Schemas["ProfileCreate"]>;
export type PreviewOut = Schemas["PreviewOut"];
export type AlertLogOut = Schemas["AlertLogOut"];
export type ResultSummary = Schemas["ResultSummary"];
export type ResultRow = Schemas["ResultRow"];
export type CompetitorListItem = Schemas["CompetitorListItem"];
export type CompetitorProfile = Schemas["CompetitorProfile"];
export type MergeSuggestion = Schemas["MergeSuggestion"];
export type QueueItemOut = Schemas["QueueItemOut"];
export type ParsedRow = Schemas["ParsedRow"];
export type ParseOut = Schemas["ParseOut"];
export type SourceOut = Schemas["SourceOut"];
export type CrawlRunOut = Schemas["CrawlRunOut"];
export type ScrapingStatus = Schemas["ScrapingStatus"];
export type SavedViewOut = Schemas["SavedViewOut"];
export type NotificationOut = Schemas["NotificationOut"];
export type NotificationPage = Schemas["NotificationPage"];
export type SearchHit = Schemas["SearchHit"];
export type Lookups = Schemas["Lookups"];
export type NoteOut = Schemas["NoteOut"];
export type AuditOut = Schemas["AuditOut"];
export type SimilarTender = Schemas["SimilarTender"];
export type SettingOut = Schemas["SettingOut"];
export type SelectorTestOut = Schemas["SelectorTestOut"];
export type CompareOut = Schemas["CompareOut"];
export type AskOut = Schemas["AskOut"];
export type ShareIn = Schemas["ShareIn"];

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export function toSearchParams(query?: Query): string {
  if (!query) return "";
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export interface ClientOptions {
  baseUrl: string;
  getToken: () => string | null;
  /** Called on 401; should try to refresh and return a new token (or null to give up). */
  refresh: () => Promise<string | null>;
  onUnauthorized?: () => void;
  credentials?: RequestCredentials;
}

export function createClient(opts: ClientOptions) {
  async function raw(path: string, init: RequestInit & { query?: Query } = {}, retry = true): Promise<Response> {
    const headers = new Headers(init.headers);
    const token = opts.getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const res = await fetch(`${opts.baseUrl}${path}${toSearchParams(init.query)}`, {
      ...init,
      headers,
      credentials: opts.credentials ?? "include",
    });
    if (res.status === 401 && retry) {
      const fresh = await opts.refresh();
      if (fresh) return raw(path, init, false);
      opts.onUnauthorized?.();
    }
    if (!res.ok) {
      let detail = res.statusText || "Request failed";
      let code = "error";
      try {
        const body = (await res.json()) as { detail?: string; code?: string };
        detail = body.detail ?? detail;
        code = body.code ?? code;
      } catch {
        /* not JSON */
      }
      throw new ApiError(res.status, code, detail);
    }
    return res;
  }

  async function json<T>(path: string, init: RequestInit & { query?: Query } = {}): Promise<T> {
    const res = await raw(path, init);
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  return {
    raw,
    get: <T>(path: string, query?: Query) => json<T>(path, { method: "GET", query }),
    post: <T>(path: string, body?: unknown, query?: Query) =>
      json<T>(path, { method: "POST", body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body), query }),
    patch: <T>(path: string, body?: unknown) => json<T>(path, { method: "PATCH", body: JSON.stringify(body ?? {}) }),
    del: <T>(path: string) => json<T>(path, { method: "DELETE" }),
    /** Fetch a file (xlsx/zip/pdf) with auth and return it as a Blob + filename. */
    async blob(path: string, query?: Query): Promise<{ blob: Blob; filename: string }> {
      const res = await raw(path, { method: "GET", query });
      const cd = res.headers.get("Content-Disposition") ?? "";
      const m = /filename="?([^";]+)"?/.exec(cd);
      return { blob: await res.blob(), filename: m?.[1] ?? "download" };
    },
  };
}

export type ApiClient = ReturnType<typeof createClient>;
export type DocumentTextOut = Schemas["DocumentTextOut"];
export type TenderDocumentOut = Schemas["TenderDocumentOut"];
export type EligibilityOut = Schemas["EligibilityOut"];
