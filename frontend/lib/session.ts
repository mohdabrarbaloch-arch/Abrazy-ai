/** Login tokens in this browser, and where to go after logging in. */
import { api } from "@/lib/api";

export function saveSession(t: { access_token: string; refresh_token?: string }) {
  localStorage.setItem("token", t.access_token);
  if (t.refresh_token) localStorage.setItem("refresh_token", t.refresh_token);
}

export function clearSession() {
  localStorage.removeItem("token");
  localStorage.removeItem("refresh_token");
}

/** Keep `next` between pages (Google and email links leave the site). Only our own paths count. */
export function rememberNext(next: string | null) {
  if (next && /^\/(?![/\\])/.test(next)) sessionStorage.setItem("after_login", next);
}

/** New users answer a few questions first; everyone else goes to the page they wanted. */
export async function pageAfterLogin(): Promise<string> {
  const next = sessionStorage.getItem("after_login") || "/chat";
  sessionStorage.removeItem("after_login");
  try {
    const me = await api.me();
    return me.user_metadata?.onboarding_complete ? next : "/onboarding";
  } catch {
    return next;
  }
}
