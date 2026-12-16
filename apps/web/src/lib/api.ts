import { useAuth } from "./auth";
import type { NodeId } from "./nodes";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export const base = (node: NodeId) => `/svc/${node}`;

async function refreshToken(): Promise<boolean> {
  const { node, refresh, setAccess, logout } = useAuth.getState();
  if (!node || !refresh) return false;
  const r = await fetch(`${base(node)}/api/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!r.ok) {
    logout();
    return false;
  }
  const j = await r.json();
  setAccess(j.access_token, j.refresh_token);
  return true;
}

function friendly(status: number, detail: string): string {
  if (status === 0) return "Cannot reach this node. Check that its service is running, then retry.";
  if (status === 401) return "Your session has expired. Sign in again.";
  if (status === 403) return detail || "Your role does not allow this action.";
  if (status >= 500) return "The server hit an error. Retry; if it persists, contact the platform administrator.";
  return detail || `Request failed (${status}).`;
}

export async function api<T = unknown>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const { node, access } = useAuth.getState();
  if (!node) throw new ApiError(401, "Not signed in");
  const headers = new Headers(init.headers);
  if (access) headers.set("Authorization", `Bearer ${access}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let r: Response;
  try {
    r = await fetch(`${base(node)}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, friendly(0, ""));
  }
  if (r.status === 401 && retry && (await refreshToken())) return api<T>(path, init, false);
  if (!r.ok) {
    let detail = "";
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not json */
    }
    throw new ApiError(r.status, friendly(r.status, detail));
  }
  const ct = r.headers.get("content-type") ?? "";
  if (ct.includes("application/json")) return r.json() as Promise<T>;
  return (await r.blob()) as unknown as T;
}

export const post = <T = unknown>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export async function login(node: NodeId, username: string, password: string) {
  let r: Response;
  try {
    r = await fetch(`${base(node)}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
  } catch {
    throw new ApiError(0, friendly(0, ""));
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, j.detail ?? friendly(r.status, ""));
  useAuth.getState().setSession(node, j.access_token, j.refresh_token, j.user);
  return j.user;
}

/** Authenticated image/blob URL (adds the bearer token). */
export async function blobUrl(path: string): Promise<string> {
  const b = await api<Blob>(path);
  return URL.createObjectURL(b);
}
