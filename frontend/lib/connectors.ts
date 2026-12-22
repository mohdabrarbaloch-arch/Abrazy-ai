/** Backend calls for connecting outside apps (`/api/integrations/*`). */
import { authFetch, errorText } from "@/lib/api";
import type { ConnectorTool } from "@/lib/connectorsData";

/** An app that really works, and how it can be connected on this server. */
export interface SupportedProvider {
  id: string;
  name: string;
  tool_count: number;
  oauth: boolean;
  token_label: string | null;
  token_help: string;
}

export interface ConnectedIntegration {
  provider: string;
  account: string | null;
  total_tools: number;
  enabled_tools: number;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await authFetch(`/api/integrations${path}`, init);
  if (!res.ok) throw new Error(await errorText(res));
  return res.json() as Promise<T>;
}

export const getSupportedProviders = async () =>
  (await call<{ providers: SupportedProvider[] }>("/catalog")).providers;

export const getConnectedIntegrations = async () =>
  (await call<{ integrations: ConnectedIntegration[] }>("/connected")).integrations;

/** Connect with a token. The server checks it with the app before saving it. */
export const connectWithToken = (provider: string, apiKey: string) =>
  call<{ account: string }>(`/${provider}/connect`, { method: "POST", body: JSON.stringify({ api_key: apiKey }) });

/** Leave for the app's own sign-in page; it returns to /integrations/callback. */
export async function connectWithSignIn(provider: string): Promise<void> {
  const { url, state } = await call<{ url: string; state: string }>(`/${provider}/connect`);
  sessionStorage.setItem("integration_state", state); // checked when the app sends us back
  window.location.href = url;
}

export const finishSignIn = (provider: string, code: string, state: string) =>
  call<{ account: string }>(`/${provider}/complete`, { method: "POST", body: JSON.stringify({ code, state }) });

export const disconnectProvider = (provider: string) => call(`/${provider}/disconnect`, { method: "POST" });

export const getProviderTools = async (provider: string) =>
  (await call<{ tools: ConnectorTool[] }>(`/${provider}/tools`)).tools;

export const updateEnabledTools = (provider: string, enabledToolIds: string[]) =>
  call(`/${provider}/tools`, { method: "PUT", body: JSON.stringify({ enabled_tools: enabledToolIds }) });
