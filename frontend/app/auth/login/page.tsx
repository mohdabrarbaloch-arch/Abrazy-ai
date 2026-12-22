"use client";
import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { api } from "../../../lib/api";
import { pageAfterLogin, rememberNext, saveSession } from "@/lib/session";
import Link from "next/link";
import { useGoogleLogin } from "@react-oauth/google";

export default function LoginPage() {
  const router = useRouter();

  // Allow scroll on auth page
  useEffect(() => {
    document.body.classList.add("auth-page");
    rememberNext(new URLSearchParams(window.location.search).get("next"));
    return () => document.body.classList.remove("auth-page");
  }, []);

  const [mode, setMode] = useState<"signin" | "signup">("signin");

  // Email states
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");

  // Status states
  const [err, setErr] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);
  const [socialLoading, setSocialLoading] = useState<string | null>(null);

  // Email Submit Handler
  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr("");
    setSuccess("");
    setLoading(true);

    try {
      if (mode === "signup") await api.register({ email, password, full_name: fullName });
      saveSession(await api.login({ email, password }));
      router.push(await pageAfterLogin());
    } catch (e: any) {
      setErr(e.message || "Something went wrong. Please check your credentials.");
    } finally {
      setLoading(false);
    }
  }

  // Google / OAuth Handler — go directly to provider redirect (kept for GitHub etc.)
  async function handleOAuth(provider: string) {
    setErr("");
    setSocialLoading(provider);
    try {
      const result = await api.oauthConnect(provider);
      if (result && result.url) {
        // Remember the state so the callback page can check the redirect really started here
        sessionStorage.setItem("oauth_state", result.state);
        window.location.href = result.url;
        return;
      }
      throw new Error("No redirect URL received from server");
    } catch (e: any) {
      setErr(`Sign-in with ${provider} failed: ${e.message}`);
    } finally {
      setSocialLoading(null);
    }
  }


  // googleLogin hook (replaces handleGoogleOAuth)
  const googleLogin = useGoogleLogin({
    flow: "implicit",
    onSuccess: async (tokenResponse) => {
      setSocialLoading("google");
      try {
        // The backend checks this token with Google and signs the user in or up
        saveSession(await api.googleLogin(tokenResponse.access_token));
        router.push(await pageAfterLogin());
      } catch (e: any) {
        setErr(e.message || "Google sign-in failed");
      } finally {
        setSocialLoading(null);
      }
    },
    onError: () => {
      setErr("Google sign-in failed. Please try again.");
      setSocialLoading(null);
    },
  });

  return (
    <div className="min-h-screen bg-[#f8f9fa] flex items-center justify-center p-4 relative">
      {/* Card */}
      <div className="w-full max-w-md bg-white rounded-[12px] shadow-lg p-8 space-y-5">
        {/* Title */}
        <h1 className="text-[24px] font-bold text-gray-900 text-center leading-tight">
          Sign in or create an account
        </h1>

        {/* Error / Success alerts */}
        {err && (
          <div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-xl text-sm flex items-start gap-2">
            <span className="text-base leading-none mt-0.5">⚠️</span>
            <span className="flex-1">{err}</span>
            <button onClick={() => setErr("")} className="text-red-400 hover:text-red-700 font-bold ml-1">×</button>
          </div>
        )}
        {success && (
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 px-4 py-3 rounded-xl text-sm flex items-start gap-2">
            <span className="text-base leading-none mt-0.5">✅</span>
            <span className="flex-1">{success}</span>
            <button onClick={() => setSuccess("")} className="text-emerald-400 hover:text-emerald-700 font-bold ml-1">×</button>
          </div>
        )}

        {/* Continue with Google */}
        {process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID && (
          <>
        <button
          type="button"
          disabled={socialLoading !== null}
          onClick={() => { setErr(""); setSocialLoading("google"); googleLogin(); }}
          className="w-full flex items-center justify-center gap-3 border border-gray-300 bg-white hover:bg-gray-50 text-gray-700 font-medium text-sm py-2.5 px-4 rounded-full shadow-sm transition-all disabled:opacity-50"
        >
          {socialLoading === "google" ? (
            <div className="w-5 h-5 border-2 border-gray-300 border-t-blue-500 rounded-full animate-spin" />
          ) : (
            <svg className="w-5 h-5 flex-shrink-0" viewBox="0 0 24 24">
              <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
              <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
              <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
              <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
            </svg>
          )}
          <span>Continue with Google</span>
        </button>

        {/* OR Divider */}
        <div className="flex items-center gap-3">
          <div className="flex-1 h-px bg-gray-200" />
          <span className="text-xs font-medium text-gray-400 uppercase tracking-widest">OR</span>
          <div className="flex-1 h-px bg-gray-200" />
        </div>
          </>
        )}

        {/* Email form */}
        <form onSubmit={handleSubmit} className="space-y-3">
          {mode === "signup" && (
            <div>
              <label className="block text-xs font-medium text-gray-700 mb-1">Full Name</label>
              <input
                type="text"
                className="w-full border border-gray-200 rounded-xl px-3.5 py-2.5 text-sm outline-none focus:border-[#1a7f4b] focus:ring-2 focus:ring-[#1a7f4b]/20 transition-all"
                placeholder="Ali Khan"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                required
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-gray-700 mb-1">Email Address</label>
            <input
              type="email"
              className="w-full border border-gray-200 rounded-xl px-3.5 py-2.5 text-sm outline-none focus:border-[#1a7f4b] focus:ring-2 focus:ring-[#1a7f4b]/20 transition-all"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>

          <div>
            <div className="flex justify-between items-center mb-1">
              <label className="block text-xs font-medium text-gray-700">Password</label>
              {mode === "signin" && (
                <Link href="/forgot-password" className="text-xs text-[#1a7f4b] hover:underline font-medium">
                  Forgot?
                </Link>
              )}
            </div>
            <input
              type="password"
              className="w-full border border-gray-200 rounded-xl px-3.5 py-2.5 text-sm outline-none focus:border-[#1a7f4b] focus:ring-2 focus:ring-[#1a7f4b]/20 transition-all"
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
            />
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full mt-1 bg-[#1a7f4b] hover:bg-[#15663d] text-white rounded-full py-2.5 text-sm font-semibold transition-all disabled:opacity-50 flex items-center justify-center gap-2"
          >
            {loading ? (
              <>
                <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                <span>Processing...</span>
              </>
            ) : mode === "signup" ? (
              "Create Account"
            ) : (
              "Sign In"
            )}
          </button>
        </form>

        {/* Toggle sign in / sign up */}
        <p className="text-center text-xs text-gray-500">
          {mode === "signin" ? (
            <>
              Don&apos;t have an account?{" "}
              <button
                type="button"
                onClick={() => { setMode("signup"); setErr(""); setSuccess(""); }}
                className="text-[#1a7f4b] font-medium hover:underline"
              >
                Sign up
              </button>
            </>
          ) : (
            <>
              Already have an account?{" "}
              <button
                type="button"
                onClick={() => { setMode("signin"); setErr(""); setSuccess(""); }}
                className="text-[#1a7f4b] font-medium hover:underline"
              >
                Sign in
              </button>
            </>
          )}
        </p>
      </div>
    </div>
  );
}
