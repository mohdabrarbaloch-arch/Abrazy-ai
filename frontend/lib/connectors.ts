/**
 * Backend calls for the Connectors modal (`/api/integrations/*`).
 * Every call sends the logged-in user's token; a 401 sends them to the login page.
 */
import { API_URL } from "@/lib/config";
import { authHeaders, handleUnauthorized } from "@/lib/api";
import type { ConnectorTool } from "@/lib/connectorsData";

export interface ConnectedIntegration {
  provider: string;
  status: string;
  total_tools: number;
  enabled_tools: number;
  connected_at: string | null;
}

export interface ConnectResult {
  success: boolean;
  error?: string;
  enabledCount?: number;
  totalTools?: number;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}/api/integrations${path}`, {
    ...init,
    headers: authHeaders({ "Content-Type": "application/json", ...(init.headers as Record<string, string>) }),
  });
  if (res.status === 401) handleUnauthorized();
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

const enc = (provider: string) => encodeURIComponent(provider.toLowerCase());

/** Integrations the current user has connected, with tool counts. */
export async function getConnectedIntegrations(): Promise<ConnectedIntegration[]> {
  const data = await call<{ integrations: ConnectedIntegration[] }>("/connected");
  return data.integrations ?? [];
}

/** Connect a provider with an API key, a sandbox token or a custom base URL. */
export async function directConnectProvider(
  provider: string,
  opts: { baseUrl?: string; apiKey?: string; accountEmail?: string } = {}
): Promise<ConnectResult> {
  try {
    const data = await call<{ ok: boolean; enabled_count: number; total_tools: number }>(
      `/${enc(provider)}/connect`,
      {
        method: "POST",
        body: JSON.stringify({
          base_url: opts.baseUrl || null,
          api_key: opts.apiKey || null,
          // Empty means "use my account email" on the backend.
          account_email: opts.accountEmail || null,
          provider_id: provider,
        }),
      }
    );
    return { success: !!data.ok, enabledCount: data.enabled_count, totalTools: data.total_tools };
  } catch (e: any) {
    return { success: false, error: e?.message || "Connection failed" };
  }
}

export async function disconnectProvider(provider: string): Promise<void> {
  await call(`/${enc(provider)}/disconnect`, { method: "POST" });
}

/** The provider's tool catalog with this user's enabled flags. */
export async function getProviderTools(provider: string): Promise<ConnectorTool[]> {
  const data = await call<{ tools: ConnectorTool[] }>(`/${enc(provider)}/tools`);
  return data.tools ?? [];
}

export async function updateEnabledTools(provider: string, enabledToolIds: string[]): Promise<void> {
  await call(`/${enc(provider)}/tools`, {
    method: "PUT",
    body: JSON.stringify({ enabled_tools: enabledToolIds }),
  });
}
