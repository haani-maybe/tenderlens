export const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

const TOKEN_KEY = "token";
export const token = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } },
  set: (v) => { try { v ? localStorage.setItem(TOKEN_KEY, v) : localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ } },
};

// Called when the server says the login is missing or expired, so the app can show the login form.
let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

async function send(path, opts = {}) {
  const t = token.get();
  const headers = { ...(opts.headers || {}), ...(t ? { Authorization: `Bearer ${t}` } : {}) };
  const r = await fetch(API + path, { ...opts, headers });
  if (!r.ok) {
    // A wrong password on /auth/* is also a 401, but must show its message, not log the person out.
    if (r.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/register")) onUnauthorized();
    const body = await r.json().catch(() => ({}));
    const d = body.detail;
    throw new Error(typeof d === "string" ? d : Array.isArray(d) ? "Check the email and password (8+ characters)" : r.statusText);
  }
  return r;
}

export const api = async (path, opts) => (await send(path, opts)).json();

// Saves a file from the API. A plain link cannot be used because the request needs the login header.
export async function download(path, filename) {
  const url = URL.createObjectURL(await (await send(path)).blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const json = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});
