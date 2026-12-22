"use client";
import { useEffect, useState } from "react";
import { api, type AgentAction } from "@/lib/api";

/** Names of the actions agents can prepare */
export const ACTION_NAMES: Record<string, string> = {
  send_email: "Send email",
  post_slack: "Post to Slack",
  notion_write: "Create Notion page",
  github_create_issue: "Create GitHub issue",
  github_list_issues: "List GitHub issues",
};

const STATUS: Record<AgentAction["status"], { text: string; tone: string }> = {
  pending: { text: "Waiting for your approval", tone: "text-amber-700 bg-amber-50 border-amber-200" },
  running: { text: "Working on it...", tone: "text-slate-600 bg-slate-50 border-slate-200" },
  done: { text: "Done", tone: "text-emerald-700 bg-emerald-50 border-emerald-200" },
  failed: { text: "Failed", tone: "text-red-700 bg-red-50 border-red-200" },
  rejected: { text: "Not sent", tone: "text-slate-600 bg-slate-50 border-slate-200" },
  expired: { text: "Expired. Ask the agent again.", tone: "text-slate-600 bg-slate-50 border-slate-200" },
};

/** Shows exactly what an agent wants to do outside Abrazy. Nothing happens until Approve. */
export default function ActionCard({ actionId, tool, args }: { actionId: string; tool: string; args: Record<string, string> }) {
  const [action, setAction] = useState<AgentAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.listActions([actionId]).then((r) => setAction(r[0] ?? null)).catch((e) => setError(e.message));
  }, [actionId]);

  const decide = async (yes: boolean) => {
    setBusy(true);
    setError("");
    try {
      setAction(await (yes ? api.approveAction(actionId) : api.rejectAction(actionId)));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const status = action?.status ?? "pending";
  const shown = action?.args ?? args ?? {};
  return (
    <div className="mt-2.5 rounded-xl border border-slate-200 bg-slate-50/60 p-3 max-w-md whitespace-normal">
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-slate-900">{ACTION_NAMES[tool] ?? tool}</span>
        <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${STATUS[status].tone}`}>{STATUS[status].text}</span>
      </div>
      <dl className="mt-2 space-y-1.5">
        {Object.entries(shown).map(([k, v]) => (
          <div key={k}>
            <dt className="text-[10px] uppercase tracking-wide text-slate-400">{k}</dt>
            <dd className="text-slate-800 whitespace-pre-wrap break-words max-h-48 overflow-y-auto">{String(v)}</dd>
          </div>
        ))}
      </dl>
      {action?.result?.error && <p className="mt-2 text-red-600">{action.result.error}</p>}
      {action?.result?.url?.startsWith("https://") && (
        <a href={action.result.url} target="_blank" rel="noopener noreferrer" className="mt-2 inline-block font-semibold text-[#00a884] hover:underline">
          Open
        </a>
      )}
      {error && <p className="mt-2 text-red-600">{error}</p>}
      {action?.status === "pending" && (
        <div className="mt-3 flex gap-2">
          <button type="button" disabled={busy} onClick={() => decide(true)} className="px-4 py-1.5 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white font-semibold disabled:opacity-50">
            {busy ? "Working..." : "Approve"}
          </button>
          <button type="button" disabled={busy} onClick={() => decide(false)} className="px-4 py-1.5 rounded-full border border-slate-300 text-slate-700 font-medium hover:bg-white disabled:opacity-50">
            Reject
          </button>
        </div>
      )}
    </div>
  );
}
