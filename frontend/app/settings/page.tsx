"use client";
import { useEffect, useState } from "react";
import ConnectorIcon from "@/components/ConnectorIcon";
import ConnectorsModal from "@/components/ConnectorsModal";
import NavigationRail from "@/components/NavigationRail";
import { api } from "@/lib/api";
import { clearSession } from "@/lib/session";
import { getConnectedIntegrations, type ConnectedIntegration } from "@/lib/connectors";

const MODEL_KEYS = [
  { store: "groq_api_key", label: "Groq", hint: "gsk_..." },
  { store: "gemini_api_key", label: "Google Gemini", hint: "AIza..." },
  { store: "openai_api_key", label: "OpenAI", hint: "sk-..." },
  { store: "anthropic_api_key", label: "Anthropic Claude", hint: "sk-ant-..." },
];

const card = "bg-white rounded-3xl border border-slate-200 p-6";
const input = "w-full px-3 py-2 border border-slate-200 rounded-xl outline-none focus:border-[#00D35A] text-sm";
const primary = "px-5 py-2 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white text-sm font-semibold disabled:opacity-50";

export default function SettingsPage() {
  const [apps, setApps] = useState<ConnectedIntegration[]>([]);
  const [showApps, setShowApps] = useState(false);
  const [modelKeys, setModelKeys] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);
  const [keys, setKeys] = useState<any[]>([]);
  const [label, setLabel] = useState("");
  const [newKey, setNewKey] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  const guard = async (work: () => Promise<void>) => {
    setError("");
    try {
      await work();
    } catch (e: any) {
      setError(e.message);
    }
  };
  const loadApps = () => guard(async () => setApps(await getConnectedIntegrations()));
  const loadKeys = () => guard(async () => setKeys(await api.listKeys()));

  useEffect(() => {
    loadApps();
    loadKeys();
    setModelKeys(Object.fromEntries(MODEL_KEYS.map((k) => [k.store, localStorage.getItem(k.store) || ""])));
  }, []);

  const saveModelKeys = () => {
    for (const { store } of MODEL_KEYS) {
      const v = modelKeys[store]?.trim();
      if (v) localStorage.setItem(store, v);
      else localStorage.removeItem(store);
    }
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="flex h-screen bg-[#F8FAFC] overflow-hidden text-slate-800">
      <NavigationRail />
      <div className="flex-1 overflow-y-auto">
        <div className="max-w-3xl mx-auto p-6 space-y-6">
          <h1 className="text-2xl font-extrabold text-slate-900 tracking-tight">Settings</h1>
          {error && <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-2xl px-4 py-3">{error}</p>}

          <section className={card}>
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="font-bold text-slate-900">Connected apps</h2>
                <p className="text-xs text-slate-500 mt-0.5">Agents prepare messages in these apps. You approve each one before it is sent.</p>
              </div>
              <button type="button" onClick={() => setShowApps(true)} className={primary}>Manage</button>
            </div>
            {apps.length > 0 && (
              <ul className="mt-4 divide-y divide-slate-100">
                {apps.map((a) => (
                  <li key={a.provider} className="py-2.5 flex items-center gap-3 text-sm">
                    <ConnectorIcon id={a.provider} name={a.provider} size={24} />
                    <span className="font-medium capitalize">{a.provider}</span>
                    <span className="text-xs text-slate-500 truncate">{a.account}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className={card}>
            <h2 className="font-bold text-slate-900">Your own AI model keys</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Optional. Add a key to use that company's models on your own account. Without one, Abrazy uses its own models.
            </p>
            <div className="grid sm:grid-cols-2 gap-4 mt-4">
              {MODEL_KEYS.map((k) => (
                <label key={k.store} className="block text-xs font-semibold text-slate-700">
                  {k.label}
                  <input
                    type="password"
                    autoComplete="off"
                    placeholder={k.hint}
                    value={modelKeys[k.store] ?? ""}
                    onChange={(e) => setModelKeys({ ...modelKeys, [k.store]: e.target.value })}
                    className={`${input} mt-1 font-mono font-normal`}
                  />
                </label>
              ))}
            </div>
            <div className="flex items-center justify-between gap-4 mt-4">
              <p className="text-xs text-slate-500">
                Saved only in this browser, without encryption. It is sent to our server with each message and not stored there. Do not save keys on a shared computer.
              </p>
              <button type="button" onClick={saveModelKeys} className={`${primary} whitespace-nowrap`}>{saved ? "Saved" : "Save keys"}</button>
            </div>
          </section>

          <section className={card}>
            <h2 className="font-bold text-slate-900">Abrazy keys for developers</h2>
            <p className="text-xs text-slate-500 mt-0.5">Use Abrazy from your own code. A key can do everything your account can, so keep it private.</p>
            {newKey && (
              <div className="mt-4 rounded-2xl border border-emerald-200 bg-emerald-50 p-4">
                <p className="text-xs font-semibold text-emerald-900">Copy this key now. It will not be shown again.</p>
                <div className="flex items-center gap-2 mt-2">
                  <code className="flex-1 break-all text-xs bg-white border border-emerald-200 rounded-lg px-3 py-2">{newKey}</code>
                  <button
                    type="button"
                    onClick={async () => {
                      await navigator.clipboard.writeText(newKey);
                      setCopied(true);
                    }}
                    className="px-4 py-2 rounded-full border border-emerald-300 text-xs font-semibold text-emerald-900"
                  >
                    {copied ? "Copied" : "Copy"}
                  </button>
                </div>
              </div>
            )}
            <ul className="mt-4 divide-y divide-slate-100">
              {keys.map((k) => (
                <li key={k.id} className="py-2.5 flex items-center justify-between gap-3 text-sm">
                  <span className="truncate">{k.label || "No name"}</span>
                  <span className="flex items-center gap-4">
                    <code className="text-xs text-slate-500">{k.prefix}...</code>
                    <button
                      type="button"
                      onClick={() => confirm(`Delete the key "${k.label || k.prefix}"? Anything using it stops working.`) && guard(async () => {
                        await api.deleteKey(k.id);
                        await loadKeys();
                      })}
                      className="text-xs font-semibold text-red-600 hover:underline"
                    >
                      Delete
                    </button>
                  </span>
                </li>
              ))}
            </ul>
            <form
              className="flex gap-2 mt-4"
              onSubmit={(e) => {
                e.preventDefault();
                guard(async () => {
                  const made = await api.createKey({ label: label.trim() });
                  setNewKey(made.key);
                  setCopied(false);
                  setLabel("");
                  await loadKeys();
                });
              }}
            >
              <input className={input} placeholder="Name for the key, e.g. My website" value={label} maxLength={100} onChange={(e) => setLabel(e.target.value)} />
              <button disabled={!label.trim()} className={`${primary} whitespace-nowrap`}>Create key</button>
            </form>
          </section>

          <section className={card}>
            <h2 className="font-bold text-slate-900">Security</h2>
            <p className="text-xs text-slate-500 mt-0.5">Lost a phone or used a shared computer? Log out everywhere, this device included.</p>
            <button
              type="button"
              onClick={() => guard(async () => {
                await api.logoutAll();
                clearSession();
                window.location.href = "/auth/login";
              })}
              className="mt-4 px-5 py-2 rounded-full border border-slate-300 text-sm font-semibold text-slate-800 hover:bg-slate-50"
            >
              Log out on all devices
            </button>
          </section>
        </div>
      </div>
      <ConnectorsModal
        isOpen={showApps}
        onClose={() => {
          setShowApps(false);
          loadApps();
        }}
      />
    </div>
  );
}
