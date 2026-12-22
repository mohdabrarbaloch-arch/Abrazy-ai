"use client";
import { useEffect, useState } from "react";
import { getConnectedIntegrations } from "@/lib/connectors";

const BUILT_IN = [
  { icon: "🔎", name: "Web search", description: "Looks up current information and gives you the links.", example: "Search the web for: " },
  { icon: "📄", name: "Read a web page", description: "Opens a public link and works with its text.", example: "Read this page and summarize it: https://" },
  { icon: "🎨", name: "Make an image", description: "Draws a picture from your description.", example: "Make an image of: " },
];

const APPS = [
  { id: "gmail", icon: "✉️", name: "Send email", description: "Writes an email and sends it from your Gmail after you approve.", example: "Write an email to " },
  { id: "slack", icon: "💬", name: "Post to Slack", description: "Posts to a channel after you approve.", example: "Post this to Slack: " },
  { id: "notion", icon: "📝", name: "Create a Notion page", description: "Saves notes as a page after you approve.", example: "Save this as a Notion page: " },
  { id: "github", icon: "🐙", name: "GitHub issues", description: "Lists issues, and creates one after you approve.", example: "Create a GitHub issue in owner/repo: " },
];

interface Props {
  isOpen: boolean;
  onClose: () => void;
  onTry: (text: string) => void;
  onConnect: () => void;
}

/** What agents can really do here. Agents choose the right tool themselves. */
export default function SkillLibraryModal({ isOpen, onClose, onTry, onConnect }: Props) {
  const [connected, setConnected] = useState<string[] | null>(null);

  useEffect(() => {
    if (isOpen) getConnectedIntegrations().then((r) => setConnected(r.map((i) => i.provider))).catch(() => setConnected([]));
  }, [isOpen]);

  if (!isOpen) return null;
  const row = (t: { icon: string; name: string; description: string; example: string }, ready: boolean) => (
    <li key={t.name} className="flex items-center gap-3 py-3">
      <span className="text-xl w-8 text-center">{t.icon}</span>
      <span className="flex-1 min-w-0">
        <span className="block text-sm font-semibold text-slate-900">{t.name}</span>
        <span className="block text-xs text-slate-500">{t.description}</span>
      </span>
      <button
        type="button"
        onClick={() => (ready ? onTry(t.example) : onConnect())}
        className={`px-4 py-1.5 rounded-full text-xs font-semibold ${ready ? "bg-[#00D35A] hover:bg-[#00be51] text-white" : "border border-slate-300 text-slate-700 hover:bg-slate-50"}`}
      >
        {ready ? "Try" : "Connect"}
      </button>
    </li>
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={onClose}>
      <div className="bg-white rounded-3xl shadow-2xl w-full max-w-lg max-h-[88vh] overflow-y-auto p-6" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 mb-4">
          <div>
            <h2 className="text-lg font-bold text-slate-900">What agents can do</h2>
            <p className="text-xs text-slate-500 mt-0.5">Just ask in the chat. The agent picks the right tool.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500">✕</button>
        </div>
        <h3 className="text-xs font-semibold text-slate-500">Always ready</h3>
        <ul className="divide-y divide-slate-100 mb-4">{BUILT_IN.map((t) => row(t, true))}</ul>
        <h3 className="text-xs font-semibold text-slate-500">With your apps</h3>
        <ul className="divide-y divide-slate-100">{APPS.map((t) => row(t, !!connected?.includes(t.id)))}</ul>
      </div>
    </div>
  );
}
