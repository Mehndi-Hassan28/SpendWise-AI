import type { ApiErrorDetail, ApiErrorEnvelope, AuthTokenResponse } from "@/lib/api/types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

const ACCESS_TOKEN_KEY = "spendwise_access_token";
const REFRESH_TOKEN_KEY = "spendwise_refresh_token";

type AuthInvalidatedListener = () => void;
const authInvalidatedListeners = new Set<AuthInvalidatedListener>();
let refreshInFlight: Promise<boolean> | null = null;

function readStorage(key: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (value) window.localStorage.setItem(key, value);
    else window.localStorage.removeItem(key);
  } catch {
    // Ignore storage errors in restricted browser contexts.
  }
}

export function getStoredAccessToken(): string | null {
  return readStorage(ACCESS_TOKEN_KEY);
}

export function setStoredAccessToken(token: string | null): void {
  writeStorage(ACCESS_TOKEN_KEY, token);
}

export function getStoredRefreshToken(): string | null {
  return readStorage(REFRESH_TOKEN_KEY);
}

export function setStoredRefreshToken(token: string | null): void {
  writeStorage(REFRESH_TOKEN_KEY, token);
}

export function setStoredAuthTokens(tokens: Pick<AuthTokenResponse, "access_token" | "refresh_token">): void {
  setStoredAccessToken(tokens.access_token);
  setStoredRefreshToken(tokens.refresh_token);
}

export function clearStoredAuthTokens(): void {
  setStoredAccessToken(null);
  setStoredRefreshToken(null);
}

export function onAuthInvalidated(listener: AuthInvalidatedListener): () => void {
  authInvalidatedListeners.add(listener);
  return () => {
    authInvalidatedListeners.delete(listener);
  };
}

function notifyAuthInvalidated(): void {
  for (const listener of authInvalidatedListeners) {
    listener();
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: ApiErrorDetail[] | null;
  requestId: string | null;

  constructor({
    message,
    status,
    code = "API_ERROR",
    details = null,
    requestId = null,
  }: {
    message: string;
    status: number;
    code?: string;
    details?: ApiErrorDetail[] | null;
    requestId?: string | null;
  }) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export type QueryParams = Record<string, string | number | boolean | null | undefined>;

function buildUrl(path: string, query?: QueryParams): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${API_BASE_URL}${normalizedPath}`;
  if (!query) return url;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const qs = search.toString();
  return qs ? `${url}?${qs}` : url;
}

const NON_REFRESHABLE_PATHS = new Set([
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/logout",
]);

async function attemptTokenRefresh(): Promise<boolean> {
  const refreshToken = getStoredRefreshToken();
  if (!refreshToken) return false;
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    try {
      const response = await fetch(buildUrl("/auth/refresh"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
        cache: "no-store",
      });
      if (!response.ok) {
        clearStoredAuthTokens();
        notifyAuthInvalidated();
        return false;
      }
      const data = (await response.json()) as Partial<AuthTokenResponse>;
      if (!data.access_token || !data.refresh_token) {
        clearStoredAuthTokens();
        notifyAuthInvalidated();
        return false;
      }
      setStoredAuthTokens({
        access_token: data.access_token,
        refresh_token: data.refresh_token,
      });
      return true;
    } catch {
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export async function apiRequest<T>(
  path: string,
  options: {
    method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
    query?: QueryParams;
    body?: unknown;
    timeoutMs?: number;
    signal?: AbortSignal;
    skipAuthRefresh?: boolean;
  } = {},
): Promise<T> {
  const {
    method = "GET",
    query,
    body,
    timeoutMs = 30_000,
    signal,
    skipAuthRefresh = false,
  } = options;
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", onExternalAbort, { once: true });
  }

  try {
    const headers: Record<string, string> = {};
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const token = getStoredAccessToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    const response = await fetch(buildUrl(normalizedPath, query), {
      method,
      headers: Object.keys(headers).length > 0 ? headers : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: controller.signal,
    });

    if (
      response.status === 401 &&
      !skipAuthRefresh &&
      !NON_REFRESHABLE_PATHS.has(normalizedPath) &&
      getStoredRefreshToken()
    ) {
      const refreshed = await attemptTokenRefresh();
      if (refreshed) {
        return apiRequest<T>(normalizedPath, {
          ...options,
          skipAuthRefresh: true,
        });
      }
    }

    if (response.status === 204) {
      return undefined as T;
    }

    const contentType = response.headers.get("content-type") ?? "";
    const parsed = contentType.includes("application/json")
      ? ((await response.json()) as unknown)
      : null;

    if (!response.ok) {
      const envelope = parsed as Partial<ApiErrorEnvelope> | null;
      const errBody = envelope?.error;
      const detailText =
        errBody?.details
          ?.map((d) => {
            if (d.field && d.message) return `${d.field}: ${d.message}`;
            return d.message ?? null;
          })
          .filter(Boolean)
          .slice(0, 3)
          .join(" • ") ?? "";
      let safeMessage: string;
      if (response.status === 401 && normalizedPath !== "/auth/login") {
        safeMessage = "Sign in required or your session expired. Please sign in to continue.";
      } else if (response.status === 403) {
        safeMessage = "You do not have permission to perform this action.";
      } else if (response.status >= 500) {
        safeMessage = "The backend service encountered an error. Please try again shortly.";
      } else if (errBody?.message) {
        safeMessage =
          detailText && response.status === 422
            ? `${errBody.message} (${detailText})`
            : errBody.message;
      } else {
        safeMessage = `Request failed with status ${response.status}.`;
      }
      throw new ApiError({
        message: safeMessage,
        status: response.status,
        code: errBody?.code ?? `HTTP_${response.status}`,
        details: response.status >= 500 ? null : (errBody?.details ?? null),
        requestId: errBody?.request_id ?? null,
      });
    }

    return parsed as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof Error && error.name === "AbortError") {
      throw new ApiError({
        message: `Request timed out after ${Math.round(timeoutMs / 1000)}s.`,
        status: 0,
        code: "REQUEST_TIMEOUT",
      });
    }
    throw new ApiError({
      message: `Cannot reach the SpendWise-AI backend at ${API_BASE_URL}. Ensure FastAPI is running and CORS allows this origin.`,
      status: 0,
      code: "NETWORK_ERROR",
    });
  } finally {
    clearTimeout(timeout);
    if (signal) signal.removeEventListener("abort", onExternalAbort);
  }
}

export function isAuthError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export function isForbiddenError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

export function getErrorMessage(error: unknown, fallback = "Unexpected error occurred."): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}
