import { errorFromResponse, networkError } from "./errors";
import { getAccessToken, refreshAccessToken } from "./session";

export const API_BASE = "/api/v1";

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH";
  body?: unknown;
  headers?: Record<string, string>;
  /** Attach the access token and refresh it once on 401. Default true. */
  auth?: boolean;
  signal?: AbortSignal;
}

export interface ApiResult<T> {
  data: T;
  status: number;
  headers: Headers;
}

async function send(path: string, options: RequestOptions, token: string | null) {
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (token !== null) headers.Authorization = `Bearer ${token}`;
  try {
    return await fetch(API_BASE + path, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? null : JSON.stringify(options.body),
      signal: options.signal ?? null,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw networkError();
  }
}

/**
 * Same-origin JSON request. On a 401 the access token is refreshed (one shared refresh)
 * and the request is sent once more; a failed refresh ends the session.
 */
export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<ApiResult<T>> {
  const auth = options.auth ?? true;
  let response = await send(path, options, auth ? getAccessToken() : null);

  if (response.status === 401 && auth) {
    let token: string;
    try {
      token = await refreshAccessToken();
    } catch {
      throw await errorFromResponse(response);
    }
    response = await send(path, options, token);
  }

  if (!response.ok) throw await errorFromResponse(response);
  const data = (response.status === 204 ? undefined : await response.json()) as T;
  return { data, status: response.status, headers: response.headers };
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await apiRequest<T>(path, signal ? { signal } : {})).data;
}

export async function apiSend<T>(
  method: "POST" | "PATCH",
  path: string,
  body?: unknown,
  options: Omit<RequestOptions, "method" | "body"> = {},
): Promise<T> {
  return (await apiRequest<T>(path, { ...options, method, body })).data;
}

export function query(params: Record<string, string | number | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") search.set(name, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}
