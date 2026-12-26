import { API_BASE_URL } from './config';

export const PHILCO_UNAUTHORIZED_EVENT = 'philco-unauthorized';

export class ApiError extends Error {
  status: number;
  details?: unknown;

  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  timeoutMs?: number;
  skipUnauthorizedEvent?: boolean;
}

export async function apiRequestWithMeta<T>(
  path: string,
  options: RequestOptions = {}
): Promise<{ data: T; headers: Headers }> {
  const { body, headers, timeoutMs = 15000, skipUnauthorizedEvent = false, ...rest } = options;
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  const resolvedHeaders = new Headers(headers);
  if (body !== undefined && !resolvedHeaders.has('Content-Type')) {
    resolvedHeaders.set('Content-Type', 'application/json');
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${API_BASE_URL}${normalizedPath}`;

  try {
    const response = await fetch(url, {
      ...rest,
      headers: resolvedHeaders,
      credentials: 'include',
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    if (response.status === 204) {
      return { data: undefined as T, headers: response.headers };
    }

    const contentType = response.headers.get('content-type') ?? '';
    const payload = contentType.includes('application/json')
      ? await response.json().catch(() => null)
      : await response.text().catch(() => null);

    if (!response.ok) {
      if (
        response.status === 401 &&
        !skipUnauthorizedEvent &&
        !normalizedPath.startsWith('/auth/login') &&
        !normalizedPath.startsWith('/auth/me') &&
        typeof window !== 'undefined'
      ) {
        window.dispatchEvent(new Event(PHILCO_UNAUTHORIZED_EVENT));
      }

      const message =
        (payload && typeof payload === 'object' && 'error' in payload && typeof payload.error === 'string'
          ? payload.error
          : payload && typeof payload === 'object' && 'message' in payload && typeof payload.message === 'string'
            ? payload.message
            : null) || `Request failed (${response.status})`;
      throw new ApiError(message, response.status, payload);
    }

    return { data: payload as T, headers: response.headers };
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError('Request timed out. Please try again.', 408);
    }
    throw new ApiError('Unable to reach the server. Check your backend URL and connection.', 0, err);
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { data } = await apiRequestWithMeta<T>(path, options);
  return data;
}
