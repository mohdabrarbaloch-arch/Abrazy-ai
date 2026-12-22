"use client";
import { useEffect, useState } from "react";
import AgentAvatar from "@/components/AgentAvatar";
import { api, type AgentInfo, type TeamTemplate } from "@/lib/api";

interface GroupCreationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onGroupCreated: (conversation: any) => void;
}

const MAX_MEMBERS = 6;

/** Put several agents in one chat. They answer in turn and read each other's answers. */
export default function GroupCreationModal({ isOpen, onClose, onGroupCreated }: GroupCreationModalProps) {
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [teams, setTeams] = useState<TeamTemplate[]>([]);
  const [name, setName] = useState("");
  const [members, setMembers] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    setName("");
    setMembers([]);
    setQuery("");
    setError("");
    Promise.all([api.listAgents(), api.teamTemplates()])
      .then(([a, t]) => {
        setAgents([...a].sort((x, y) => x.name.localeCompare(y.name)));
        setTeams(t);
      })
      .catch((e) => setError(e.message));
  }, [isOpen]);

  if (!isOpen) return null;

  const toggle = (id: string) => setMembers((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id]));
  const q = query.trim().toLowerCase();
  const shown = agents.filter((a) => !q || `${a.name} ${a.description} ${a.category}`.toLowerCase().includes(q));

  const create = async () => {
    setBusy(true);
    setError("");
    try {
      const title = name.trim() || members.map((id) => agents.find((a) => a.id === id)?.name).slice(0, 2).join(" & ");
      onGroupCreated(await api.createConversation({ title, is_group: true, member_agent_ids: members }));
      onClose();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={onClose}>
      <div className="bg-white rounded-3xl shadow-2xl w-full max-w-2xl max-h-[90vh] flex flex-col overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="px-6 py-4 border-b border-slate-100 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-slate-900">New group of agents</h2>
            <p className="text-xs text-slate-500">They answer in this order and build on each other's answers.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-500">✕</button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4 space-y-5">
          <div className="flex flex-wrap gap-2">
            {teams.map((t) => (
              <button
                key={t.id}
                type="button"
                title={t.description}
                onClick={() => {
                  setName(t.name);
                  setMembers(t.members.map((m) => m.id));
                }}
                className="px-3 py-1.5 rounded-full border border-slate-200 text-xs font-medium text-slate-700 hover:border-emerald-400 hover:bg-emerald-50"
              >
                {t.icon} {t.name}
              </button>
            ))}
          </div>
          <label className="block text-xs font-semibold text-slate-700">
            Group name
            <input
              value={name}
              maxLength={80}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Shop launch"
              className="mt-1 w-full px-3.5 py-2 border border-slate-200 rounded-xl text-sm font-normal outline-none focus:border-[#00D35A]"
            />
          </label>
          <div>
            <div className="flex items-center justify-between gap-3 mb-2">
              <span className="text-xs font-semibold text-slate-700">Agents ({members.length} of {MAX_MEMBERS})</span>
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search agents" className="px-3 py-1.5 border border-slate-200 rounded-full text-xs outline-none focus:border-[#00D35A]" />
            </div>
            <div className="grid sm:grid-cols-2 gap-2">
              {shown.map((a) => {
                const at = members.indexOf(a.id);
                return (
                  <button
                    key={a.id}
                    type="button"
                    disabled={at < 0 && members.length >= MAX_MEMBERS}
                    onClick={() => toggle(a.id)}
                    className={`flex items-center gap-2.5 p-2.5 rounded-xl border text-left disabled:opacity-40 ${at >= 0 ? "border-[#00D35A] bg-emerald-50/60" : "border-slate-200 hover:border-slate-300"}`}
                  >
                    <AgentAvatar avatar={a.avatar} className="w-9 h-9 text-lg bg-slate-50" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-xs font-semibold text-slate-900 truncate">{a.name}</span>
                      <span className="block text-[11px] text-slate-500 truncate">{a.description}</span>
                    </span>
                    {at >= 0 && <span className="w-5 h-5 rounded-full bg-[#00D35A] text-white text-[10px] font-bold flex items-center justify-center">{at + 1}</span>}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div className="px-6 py-4 border-t border-slate-100 flex items-center justify-between gap-3">
          <span className="text-xs text-red-600">{error}</span>
          <button type="button" disabled={busy || members.length === 0} onClick={create} className="px-6 py-2 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white text-sm font-semibold disabled:opacity-50">
            {busy ? "Creating..." : "Create group"}
          </button>
        </div>
      </div>
    </div>
  );
}
