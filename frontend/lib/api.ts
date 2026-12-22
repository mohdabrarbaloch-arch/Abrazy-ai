import { API_URL } from "../lib/config";

export function token(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

/** Authorization header for raw fetch() calls outside `req`. */
export function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const t = token();
  return t ? { ...extra, Authorization: `Bearer ${t}` } : { ...extra };
}

/** Session expired or missing: clear it and send the user to the login page. */
export function handleUnauthorized(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem("token");
  localStorage.removeItem("refresh_token");
  if (!window.location.pathname.startsWith("/auth")) {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = `/auth/login?next=${next}`;
  }
}

let refreshing: Promise<boolean> | null = null;

/** Get a new access token with the refresh token. Parallel callers share one request. */
function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      const refresh_token = localStorage.getItem("refresh_token");
      if (!refresh_token) return false;
      try {
        const res = await fetch(`${API_URL}/api/auth/refresh`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token }),
        });
        if (!res.ok) return false;
        const t = await res.json();
        localStorage.setItem("token", t.access_token);
        localStorage.setItem("refresh_token", t.refresh_token);
        return true;
      } catch {
        return false;
      }
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

/** fetch() with the user's login. Renews an expired session once, then sends them to log in. */
export async function authFetch(path: string, opts: RequestInit = {}): Promise<Response> {
  const send = () => {
    const headers = new Headers(opts.headers);
    const t = token();
    if (t) headers.set("Authorization", `Bearer ${t}`);
    if (opts.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    return fetch(`${API_URL}${path}`, { ...opts, headers });
  };
  let res = await send();
  // Wrong password on the login form is also a 401: only sessions can be renewed
  if (res.status === 401 && !path.startsWith("/api/auth/login") && typeof window !== "undefined") {
    if (await refreshSession()) res = await send();
    if (res.status === 401) handleUnauthorized();
  }
  return res;
}

/** The server's reason in plain words. Validation errors arrive as a list. */
export async function errorText(res: Response): Promise<string> {
  const err = await res.json().catch(() => ({}));
  if (typeof err.detail === "string") return err.detail;
  if (Array.isArray(err.detail)) return err.detail.map((d: any) => d.msg).join(". ");
  return `Something went wrong (${res.status}). Please try again.`;
}

async function req<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const res = await authFetch(path, opts);
  if (!res.ok) throw new Error(await errorText(res));
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export interface AgentInfo {
  id: string;
  name: string;
  description: string;
  avatar: string;
  category: string;
  tags: string[];
  tools: string[];
  is_official: boolean;
}

export interface TeamTemplate {
  id: string;
  name: string;
  description: string;
  category: string;
  icon: string;
  members: { id: string; name: string; avatar: string; description: string }[];
}

export interface AgentAction {
  id: string;
  tool: string;
  args: Record<string, string>;
  summary: string;
  status: "pending" | "running" | "done" | "failed" | "rejected" | "expired";
  result: { error?: string; url?: string } | null;
}

export const api = {
  // auth
  register: (b: { email: string; password: string; full_name?: string }) => req("/api/auth/register", { method: "POST", body: JSON.stringify(b) }),
  login: (b: { email: string; password: string }) => req<{ access_token: string; refresh_token: string }>("/api/auth/login", { method: "POST", body: JSON.stringify(b) }),
  me: () => req<{ id: string; email: string; full_name?: string | null; user_metadata?: Record<string, any> | null }>("/api/auth/me"),
  logoutAll: () => req<void>("/api/auth/logout-all", { method: "POST" }),
  updateProfile: (b: any) => req("/api/auth/profile", { method: "PATCH", body: JSON.stringify(b) }),
  sendMagicLink: (b: { email: string }) => req("/api/auth/magic-link", { method: "POST", body: JSON.stringify(b) }),
  verifyMagicLink: (token: string) => req<{ access_token: string; refresh_token: string }>("/api/auth/magic-link/verify", { method: "POST", body: JSON.stringify({ token }) }),
  oauthConnect: (provider: string) => req<{ url: string; state: string }>(`/api/auth/oauth/${provider}/connect`),
  // One-time code from the OAuth redirect -> tokens (tokens never travel in URLs)
  oauthExchange: (loginCode: string) => req<{ access_token: string; refresh_token: string }>("/api/auth/oauth/exchange", { method: "POST", body: JSON.stringify({ login_code: loginCode }) }),
  // Google access token from @react-oauth/google; the backend verifies it with Google
  googleLogin: (accessToken: string) => req<{ access_token: string; refresh_token: string }>("/api/auth/google/token", { method: "POST", body: JSON.stringify({ access_token: accessToken }) }),
  // agents
  listAgents: (official?: boolean) => req<AgentInfo[]>(`/api/agents${official === undefined ? "" : `?is_official=${official}`}`),
  teamTemplates: () => req<TeamTemplate[]>("/api/agents/teams/templates"),
  createAgent: (b: Partial<AgentInfo> & { name: string; system_prompt?: string }) => req<AgentInfo>("/api/agents", { method: "POST", body: JSON.stringify(b) }),
  deleteAgent: (id: string) => req(`/api/agents/${id}`, { method: "DELETE" }),
  // tasks
  listTasks: () => req<any[]>("/api/tasks"),
  createTask: (b: any) => req("/api/tasks", { method: "POST", body: JSON.stringify(b) }),
  // integrations
  listIntegrations: () => req<any[]>("/api/integrations"),
  // keys
  listKeys: () => req<any[]>("/api/api-keys"),
  createKey: (b: { label: string }) => req<{ id: string; key: string }>("/api/api-keys", { method: "POST", body: JSON.stringify(b) }),
  deleteKey: (id: string) => req(`/api/api-keys/${id}`, { method: "DELETE" }),
  // chat (SSE)
  chat: (b: any, signal?: AbortSignal) => authFetch("/api/tasks/chat/stream", { method: "POST", body: JSON.stringify(b), signal }),
  improvePrompt: (prompt: string) => req<{ enhanced_prompt: string }>("/api/enhance-prompt", { method: "POST", body: JSON.stringify({ prompt }) }),
  // things agents want to do outside Abrazy, waiting for the user's yes
  listActions: (ids: string[]) => req<AgentAction[]>(`/api/actions?ids=${ids.join(",")}`),
  approveAction: (id: string) => req<AgentAction>(`/api/actions/${id}/approve`, { method: "POST" }),
  rejectAction: (id: string) => req<AgentAction>(`/api/actions/${id}/reject`, { method: "POST" }),
  // memory
  addMemory: (b: { title: string; content: string }) => req<any>("/api/memory/nodes", { method: "POST", body: JSON.stringify(b) }),
  deleteMemory: (id: string) => req<void>(`/api/memory/nodes/${id}`, { method: "DELETE" }),
  // conversations
  listConversations: () => req<any[]>("/api/conversations"),
  createConversation: (b: { title?: string; is_group?: boolean; agent_id?: string; member_agent_ids?: string[] }) => req<any>("/api/conversations", { method: "POST", body: JSON.stringify(b) }),
  getConversation: (id: string) => req<any>(`/api/conversations/${id}`),
  deleteConversation: (id: string) => req(`/api/conversations/${id}`, { method: "DELETE" }),
  listMessages: (conversationId: string) => req<any[]>(`/api/conversations/${conversationId}/messages`),
  createMessage: (conversationId: string, b: { content: string; sender_type?: string; sender_id?: string; sender_name?: string }) => req<any>(`/api/conversations/${conversationId}/messages`, { method: "POST", body: JSON.stringify(b) }),
  // models
  models: () => req<{ default: string; default_provider: string; models: { id: string; name: string; provider: string; available: boolean }[] }>("/api/models"),
  // automations
  listAutomations: (category?: string) => req<any[]>(`/api/automations${category ? `?category=${category}` : ""}`),
  createAutomation: (b: any) => req<any>("/api/automations", { method: "POST", body: JSON.stringify(b) }),
  toggleAutomation: (id: string) => req<any>(`/api/automations/${id}/toggle`, { method: "PATCH" }),
  runAutomation: (id: string) => req<any>(`/api/automations/${id}/run`, { method: "POST" }),
  updateAutomation: (id: string, b: any) => req<any>(`/api/automations/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  deleteAutomation: (id: string) => req(`/api/automations/${id}`, { method: "DELETE" }),
  // feed
  getFeed: (filter?: string) => req<any[]>(`/api/feed${filter ? `?filter_type=${filter}` : ""}`),
  // ws
  ws: (taskId: string) => {
    const proto = API_URL.startsWith("https") ? "wss" : "ws";
    const base = API_URL.replace(/^https?/, proto);
    return new WebSocket(`${base}/ws/tasks/${taskId}?token=${token()}`);
  },
};
