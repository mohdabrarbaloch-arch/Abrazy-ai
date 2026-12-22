"use client";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";

/** No password needed: we email a link that logs the user in. */
export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  return (
    <div className="min-h-screen bg-[#f8f9fa] flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-8 w-full max-w-sm">
        <h1 className="text-xl font-bold text-gray-900">{sent ? "Check your email" : "Log in without your password"}</h1>
        <p className="text-sm text-gray-600 mt-2">
          {sent ? `If ${email} has an account, a login link is on its way. It works once and expires soon.` : "Enter your email and we will send you a login link."}
        </p>
        {!sent && (
          <form
            className="mt-5 space-y-3"
            onSubmit={async (e) => {
              e.preventDefault();
              setBusy(true);
              setError("");
              try {
                await api.sendMagicLink({ email: email.trim() });
                setSent(true);
              } catch (e: any) {
                setError(e.message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <label className="block text-xs font-medium text-gray-700">
              Email
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full px-3 py-2.5 border border-gray-200 rounded-xl text-sm outline-none focus:border-[#1a7f4b]" />
            </label>
            {error && <p className="text-sm text-red-600">{error}</p>}
            <button disabled={busy} className="w-full py-2.5 rounded-xl bg-[#1a7f4b] hover:bg-[#15663d] text-white text-sm font-semibold disabled:opacity-50">
              {busy ? "Sending..." : "Send login link"}
            </button>
          </form>
        )}
        <Link href="/auth/login" className="mt-5 inline-block text-sm font-medium text-[#1a7f4b] hover:underline">Back to login</Link>
      </div>
    </div>
  );
}
