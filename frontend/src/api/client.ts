// The API client. Every request is same-origin with the session cookie; every
// state-changing request carries the X-Ardva-Client header the API requires.

export type ErrorBody = { code: string; message: string; details?: Record<string, unknown> };

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;
  constructor(status: number, body: ErrorBody) {
    super(body.message);
    this.status = status;
    this.code = body.code;
    this.details = body.details ?? {};
  }
}

type Listener = (error: ApiError) => void;
const signedOutListeners = new Set<Listener>();

export function onSignedOut(listener: Listener): () => void {
  signedOutListeners.add(listener);
  return () => signedOutListeners.delete(listener);
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (method !== "GET") headers["X-Ardva-Client"] = "web";
  let response: Response, text: string;
  try {
    response = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
    if (response.status === 204) { changed(method, path); return undefined as T; }
    text = await response.text();
  } catch {
    throw unreachable(method);
  }
  let data;
  try { data = text ? JSON.parse(text) : undefined; } catch { throw unreachable(method, response.status); }
  if (!response.ok) {
    const error = new ApiError(response.status, data?.error ?? { code: "error", message: response.statusText });
    if (response.status === 401 && error.code !== "sign_in_failed" && error.code !== "signature_failed"
        && error.code !== "mfa_failed") {
      signedOutListeners.forEach((l) => l(error));
    }
    throw error;
  }
  changed(method, path);
  return data as T;
}

// Without an answer nobody knows whether a change was saved, so the message says so and never claims either.
function unreachable(method: string, status = 0): ApiError {
  return new ApiError(status, { code: "unreachable", message: method === "GET"
    ? "The server cannot be reached. Check your connection and try again."
    : "The connection was lost before the server answered. Reload the page and check whether this was saved before you try again." });
}

// After a change the server accepted, the list of waiting tasks may be different.
const changeListeners = new Set<() => void>();
export function onChange(listener: () => void): () => void {
  changeListeners.add(listener);
  return () => changeListeners.delete(listener);
}
function changed(method: string, path: string) { if (method !== "GET" && !path.startsWith("/api/v1/auth/")) changeListeners.forEach((l) => l()); }

/** Sends one file and reports how much of it has gone (0 to 1). fetch cannot report this. */
function uploadFile<T>(path: string, form: FormData, onProgress: (part: number) => void): Promise<T> {
  return new Promise((done, fail) => {
    const x = new XMLHttpRequest();
    x.open("POST", path);
    x.setRequestHeader("Accept", "application/json");
    x.setRequestHeader("X-Ardva-Client", "web");
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total); };
    x.onerror = () => fail(unreachable("POST"));
    x.onload = () => {
      let data;
      try { data = x.responseText ? JSON.parse(x.responseText) : undefined; } catch { fail(unreachable("POST", x.status)); return; }
      if (x.status >= 200 && x.status < 300) { done(data as T); return; }
      const error = new ApiError(x.status, data?.error ?? { code: "error", message: x.statusText });
      if (x.status === 401) signedOutListeners.forEach((l) => l(error));
      fail(error);
    };
    x.send(form);
  });
}

/** An answer that is a file. An error is read and told as in every other request. */
async function fileAnswer(path: string, init?: RequestInit): Promise<Response> {
  let r: Response;
  try { r = await fetch(path, { credentials: "same-origin", ...init }); } catch { throw unreachable("GET"); }
  if (r.ok) return r;
  let data; try { data = await r.json(); } catch { throw unreachable("GET", r.status); }
  const error = new ApiError(r.status, data?.error ?? { code: "error", message: r.statusText });
  if (r.status === 401) signedOutListeners.forEach((l) => l(error));
  throw error;
}
async function whole(r: Response): Promise<ArrayBuffer> {
  try { return await r.arrayBuffer(); } catch { throw unreachable("GET"); }  // cut off half way
}

/** A page the server draws (a PDF or Word file) from what is on the screen. Nothing is stored. */
const bytes = async (path: string, body: unknown): Promise<ArrayBuffer> => whole(await fileAnswer(path,
  { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json", "X-Ardva-Client": "web", Accept: "application/json, */*" } }));

/** The name the server gives a file: the full one when there is one, else the plain one. */
export function fileName(disposition: string | null): string {
  const full = /filename\*=UTF-8''([^;]+)/i.exec(disposition ?? "")?.[1];
  if (full) try { return decodeURIComponent(full); } catch { /* the plain name */ }
  return /filename="([^"]+)"/i.exec(disposition ?? "")?.[1] ?? "download";
}

/** A file the server keeps or prints, with its name. */
async function file(path: string): Promise<{ data: ArrayBuffer; name: string; type: string }> {
  const r = await fileAnswer(path);
  return { data: await whole(r), name: fileName(r.headers.get("Content-Disposition")), type: r.headers.get("Content-Type") ?? "application/octet-stream" };
}

export const api = {
  bytes,
  file,
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  upload: <T>(path: string, form: FormData) => request<T>("POST", path, form),
  uploadFile,
};

export function query(params: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  });
  const s = q.toString();
  return s ? `?${s}` : "";
}
