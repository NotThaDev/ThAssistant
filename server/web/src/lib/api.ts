type Method = 'GET' | 'POST' | 'PUT' | 'DELETE';

export class ApiFailure extends Error {
  readonly status: number; // 0 = the server did not answer
  readonly code: string;
  readonly fields: string[];

  constructor(status: number, code: string, fields: string[] = []) {
    super(code);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export const MESSAGES: Record<string, string> = {
  wrong_password: 'Wrong password',
  too_many_attempts: 'Too many attempts, try again in a minute',
  login_disabled: 'Sign-in is disabled. Set ADMIN_PASSWORD in server/.env and restart the server.',
  bad_secret_key: 'SECRET_KEY is missing or not valid. Set it in server/.env (see .env.example) and restart the server.',
  db_unavailable: 'The database is not reachable.',
  city_search_unavailable: 'City search is not available right now.',
  invalid_input: 'Some fields are not valid.',
  board_offline: 'The board is not connected. Check that it is on.',
  weather_unavailable: 'The weather is not available right now.',
};

export function errorText(err: unknown): string {
  if (!(err instanceof ApiFailure)) {
    console.error(err); // a bug in this page, not an answer from the server
    return 'Something went wrong. Reload the page.';
  }
  if (err.status === 0) return 'Cannot reach the server.';
  return MESSAGES[err.code] || 'Request failed (' + err.status + ').';
}

let onExpired = (): void => {};

export function onSessionExpired(handler: () => void) {
  onExpired = handler;
}

async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch('/api' + path, init);
  } catch {
    throw new ApiFailure(0, 'network');
  }
  if (res.status === 401 && path !== '/login') onExpired();
  if (res.ok) {
    if (res.status === 204) return undefined as T;
    try {
      return await res.json();
    } catch {
      throw new ApiFailure(res.status, 'bad_response');
    }
  }
  let data: { error?: unknown; fields?: unknown } | null = null;
  try {
    data = await res.json();
  } catch {
    // Not JSON: keep the generic code.
  }
  const code = data && typeof data.error === 'string' ? data.error : 'http_' + res.status;
  const fields = data && Array.isArray(data.fields) ? data.fields.filter((f: unknown): f is string => typeof f === 'string') : [];
  throw new ApiFailure(res.status, code, fields);
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T = void>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T = void>(path: string, body?: unknown) => request<T>('PUT', path, body),
  del: <T = void>(path: string) => request<T>('DELETE', path),
};
