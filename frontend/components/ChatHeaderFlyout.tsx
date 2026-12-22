"use client";
import { useState } from "react";
import AgentAvatar from "@/components/AgentAvatar";

interface ChatHeaderFlyoutProps {
  isOpen: boolean;
  onClose: () => void;
  onCreateGroup: () => void;
  onDelete: () => Promise<void>;
  members: { id: string; name: string; avatar: string }[];
  agentName: string;
  agentAvatar: string;
}

export default function ChatHeaderFlyout({ isOpen, onClose, onCreateGroup, onDelete, members, agentName, agentAvatar }: ChatHeaderFlyoutProps) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!isOpen) return null;

  const close = () => {
    setSure(false);
    onClose();
  };

  return (
    <>
      <div className="fixed inset-0 z-40" onClick={close} />
      <div className="fixed top-16 right-4 w-80 bg-white rounded-2xl shadow-2xl border border-slate-200 z-50 overflow-hidden text-sm">
        <div className="p-4 border-b border-slate-100 flex items-center gap-3">
          <AgentAvatar avatar={agentAvatar} className="w-10 h-10 text-xl bg-slate-50" />
          <span className="font-semibold text-slate-900 truncate">{agentName}</span>
        </div>
        {members.length > 0 && (
          <ul className="px-4 py-3 border-b border-slate-100 space-y-2 max-h-60 overflow-y-auto">
            {members.map((m) => (
              <li key={m.id} className="flex items-center gap-2 text-xs text-slate-700">
                <AgentAvatar avatar={m.avatar} className="w-6 h-6 bg-slate-50" />
                {m.name}
              </li>
            ))}
          </ul>
        )}
        <div className="p-2">
          <button type="button" onClick={onCreateGroup} className="w-full text-left px-3 py-2.5 rounded-lg hover:bg-slate-50 font-medium text-slate-800">
            New group of agents
          </button>
          {sure ? (
            <div className="px-3 py-2.5 rounded-lg bg-red-50 text-red-800">
              <p className="text-xs">Delete this chat and all its messages? This cannot be undone.</p>
              <div className="flex gap-2 mt-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    await onDelete();
                    setBusy(false);
                    close();
                  }}
                  className="px-3 py-1 rounded-full bg-red-600 text-white text-xs font-semibold disabled:opacity-50"
                >
                  {busy ? "Deleting..." : "Delete"}
                </button>
                <button type="button" onClick={() => setSure(false)} className="px-3 py-1 rounded-full border border-red-200 text-xs font-medium">Keep</button>
              </div>
            </div>
          ) : (
            <button type="button" onClick={() => setSure(true)} className="w-full text-left px-3 py-2.5 rounded-lg hover:bg-red-50 font-medium text-red-600">
              Delete chat
            </button>
          )}
        </div>
      </div>
    </>
  );
}
