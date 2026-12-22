"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { finishSignIn } from "@/lib/connectors";

/** The app (Gmail, Slack...) sends the user back here after its own sign-in page. */
function IntegrationCallback() {
  const router = useRouter();
  const params = useSearchParams();
  const started = useRef(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (started.current) return; // the code works only once
    started.current = true;
    const provider = params.get("provider");
    const code = params.get("code");
    const state = params.get("state");
    const expected = sessionStorage.getItem("integration_state");
    sessionStorage.removeItem("integration_state");
    if (params.get("error")) setError("You cancelled the connection. Nothing was changed.");
    else if (!provider || !code || !state || state !== expected) setError("This link did not start here. Please connect the app again.");
    else
      finishSignIn(provider, code, state)
        .then(() => router.replace(`/chat?connected=${encodeURIComponent(provider)}`))
        .catch((e) => setError(e.message));
  }, [params, router]);

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 p-6">
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-8 text-center max-w-md w-full">
        <h1 className="text-lg font-bold text-slate-900">{error ? "Not connected" : "Connecting your app..."}</h1>
        <p className="text-sm text-slate-600 mt-2">{error || "This takes a few seconds."}</p>
        {error && (
          <Link href="/chat" className="mt-5 inline-block px-5 py-2 rounded-full bg-[#00D35A] text-white text-sm font-semibold">
            Back to chat
          </Link>
        )}
      </div>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense>
      <IntegrationCallback />
    </Suspense>
  );
}
