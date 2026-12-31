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
  bad_secret_key: 'SECRET_KEY in server/.env is not valid. Correct it, or leave it empty, and restart the server.',
  setup_needed: 'No password yet. Reload the page to choose one.',
  already_set: 'A password is already set. Reload the page to sign in.',
  local_only: 'The first password can be chosen only on the computer that runs the server, at http://localhost:8000.',
  db_unavailable: 'The database is not reachable.',
  city_search_unavailable: 'City search is not available right now.',
  invalid_input: 'Some fields are not valid.',
  board_offline: 'The board is not connected. Check that it is on.',
  weather_unavailable: 'The weather is not available right now.',
  not_encrypted: 'Open this page on the computer that runs Tha, at http://localhost:8000, to type the token: here the connection is not encrypted.',
  busy: 'A certificate is being requested. Wait for it to end.',
  short_password: 'ADMIN_PASSWORD in server/.env is shorter than 8 characters: make it longer to open the page to other devices.',
  bad_domain: 'This is not a valid domain. Write only the name, like tha.example.com.',
  token_rejected: 'Cloudflare rejected the token.',
  domain_not_found: 'The token does not see this domain. Check its permissions and the domain.',
  cloudflare_unreachable: 'Cloudflare did not answer. Try again.',
  certificate_failed: 'The certificate could not be obtained. Check that the token can edit the DNS. The reason is in the log: docker compose logs server.',
  rate_limited: "Let's Encrypt refuses new attempts for now. Try again in some hours.",
  token_unreadable: 'The saved token cannot be read because SECRET_KEY changed. Type it again.',
  builder_off: 'The builder is not running.',
  github_unavailable: 'The firmware could not be downloaded from GitHub. Try again later.',
  already_updating: 'An update is already in progress.',
  needs_cable: 'This board needs one more install over USB, from Settings, Boards. After that it updates from here.',
  board_busy: 'The board is in a conversation or has a timer. Try again when it is free.',
  battery_low: 'The battery is below 30%. Connect the board to power and try again.',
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
    if (res.status === 204 || res.status === 202) return undefined as T; // no body to read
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
