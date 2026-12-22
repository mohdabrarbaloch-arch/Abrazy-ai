"use client";
import React, { useCallback, useEffect, useState } from "react";
import { ACTION_NAMES } from "./ActionCard";
import ConnectorIcon from "./ConnectorIcon";
import { ALL_CONNECTOR_APPS, type ConnectorApp, type ConnectorTool } from "@/lib/connectorsData";
import {
  connectWithSignIn,
  connectWithToken,
  disconnectProvider,
  getConnectedIntegrations,
  getProviderTools,
  getSupportedProviders,
  updateEnabledTools,
  type SupportedProvider,
} from "@/lib/connectors";

interface ConnectorsModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export default function ConnectorsModal({ isOpen, onClose }: ConnectorsModalProps) {
  const [connectors, setConnectors] = useState<ConnectorApp[]>(ALL_CONNECTOR_APPS);
  const [providers, setProviders] = useState<SupportedProvider[]>([]);
  const [selectedId, setSelectedId] = useState("gmail");
  const [activeTab, setActiveTab] = useState<"connected" | "all">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [phoneDetail, setPhoneDetail] = useState(false); // small screens show the list or one app

  const [currentTools, setCurrentTools] = useState<ConnectorTool[]>([]);
  const [loadingTools, setLoadingTools] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  const [tokenInput, setTokenInput] = useState("");
  const [connecting, setConnecting] = useState(false);

  const selectedConnector = connectors.find((c) => c.id === selectedId) ?? connectors[0];
  const provider = providers.find((p) => p.id === selectedConnector.id);

  // Which apps work, and which are connected, comes from the server every time the window opens
  const refresh = useCallback(async () => {
    try {
      const [supported, connected] = await Promise.all([getSupportedProviders(), getConnectedIntegrations()]);
      setProviders(supported);
      const works = new Set(supported.map((p) => p.id));
      setConnectors(
        ALL_CONNECTOR_APPS.map((app) => {
          const mine = connected.find((c) => c.provider === app.id);
          return { ...app, supported: works.has(app.id), connected: !!mine, account: mine?.account };
        }).sort((a, b) => Number(b.connected) - Number(a.connected) || Number(b.supported) - Number(a.supported))
      );
    } catch (e: any) {
      setNotice({ ok: false, text: e.message });
    }
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    setNotice(null);
    refresh();
  }, [isOpen, refresh]);

  useEffect(() => {
    setTokenInput("");
    setNotice(null);
    setCurrentTools([]);
    if (!isOpen || !selectedConnector.connected) return;
    setLoadingTools(true);
    getProviderTools(selectedConnector.id)
      .then(setCurrentTools)
      .catch((e) => setNotice({ ok: false, text: e.message }))
      .finally(() => setLoadingTools(false));
  }, [isOpen, selectedConnector.id, selectedConnector.connected]);

  if (!isOpen) return null;

  // Counts
  const connectedApps = connectors.filter((c) => c.connected);
  const connectedCount = connectedApps.length;

  // Filtered list
  const filteredList = connectors.filter((app) => {
    const matchesTab = activeTab === "all" || (activeTab === "connected" && app.connected);
    const q = searchQuery.toLowerCase().trim();
    const matchesSearch =
      !q ||
      app.name.toLowerCase().includes(q) ||
      app.description.toLowerCase().includes(q) ||
      app.category.toLowerCase().includes(q);
    return matchesTab && matchesSearch;
  });

  // Calculate enabled count
  const enabledToolsCount = currentTools.filter((t) => t.enabled).length;
  const totalToolsCount = currentTools.length;

  const run = async (work: () => Promise<unknown>, done?: string) => {
    setConnecting(true);
    setNotice(null);
    try {
      await work();
      await refresh();
      if (done) setNotice({ ok: true, text: done });
    } catch (e: any) {
      setNotice({ ok: false, text: e.message });
    } finally {
      setConnecting(false);
    }
  };

  const handleDisconnect = () => run(() => disconnectProvider(selectedConnector.id));

  // Toggle single tool
  const handleToggleTool = (toolId: string) => {
    setCurrentTools((prev) =>
      prev.map((t) => (t.id === toolId ? { ...t, enabled: !t.enabled } : t))
    );
  };

  // Toggle all tools
  const handleToggleAll = () => {
    const allEnabled = currentTools.every((t) => t.enabled);
    setCurrentTools((prev) => prev.map((t) => ({ ...t, enabled: !allEnabled })));
  };

  const handleSaveDone = async () => {
    setIsSaving(true);
    setNotice(null);
    try {
      await updateEnabledTools(selectedConnector.id, currentTools.filter((t) => t.enabled).map((t) => t.id));
      setNotice({ ok: true, text: "Saved" });
    } catch (e: any) {
      setNotice({ ok: false, text: e.message });
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={onClose}
    >
      {/* Modal Dialog Box */}
      <div
        className="relative bg-white rounded-3xl shadow-2xl w-full max-w-6xl h-[88vh] flex overflow-hidden border border-gray-100"
        onClick={(e) => e.stopPropagation()}
      >
        {/* ================= LEFT SIDEBAR ================= */}
        <div className={`${phoneDetail ? "hidden md:flex" : "flex"} w-full md:w-[330px] border-r border-gray-100 flex-col bg-white flex-shrink-0`}>
          {/* Header */}
          <div className="p-5 pb-3 border-b border-gray-100">
            <div className="flex items-baseline justify-between">
              <h2 className="text-xl font-bold text-gray-900 tracking-tight">Connectors</h2>
              <span className="text-xs text-gray-400 font-medium">
                {connectedCount} connected · {providers.length} available
              </span>
              <button type="button" onClick={onClose} aria-label="Close" className="md:hidden text-gray-500">✕</button>
            </div>
            <p className="text-xs text-gray-400 mt-0.5">Connect apps to extend your agent.</p>

            {/* Search Input */}
            <div className="relative mt-3">
              <div className="flex items-center gap-2 px-3 py-2 border border-gray-200 rounded-full focus-within:ring-2 focus-within:ring-emerald-500/20 focus-within:border-emerald-500 transition-all bg-white">
                <svg className="w-4 h-4 text-gray-400 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                </svg>
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search connectors..."
                  className="w-full text-xs text-gray-800 placeholder-gray-400 bg-transparent outline-none"
                />
                {searchQuery && (
                  <button onClick={() => setSearchQuery("")} className="text-gray-400 hover:text-gray-600 text-xs">
                    ✕
                  </button>
                )}
              </div>
            </div>

            {/* Pill Tabs: Connected (X) | All */}
            <div className="flex bg-gray-100/90 rounded-full p-1 mt-3 gap-1">
              <button
                onClick={() => setActiveTab("connected")}
                className={`flex-1 py-1.5 px-3 rounded-full text-xs font-semibold transition-all ${
                  activeTab === "connected"
                    ? "bg-white text-gray-900 shadow-sm"
                    : "text-gray-500 hover:text-gray-800"
                }`}
              >
                Connected ({connectedCount})
              </button>
              <button
                onClick={() => setActiveTab("all")}
                className={`flex-1 py-1.5 px-3 rounded-full text-xs font-semibold transition-all ${
                  activeTab === "all"
                    ? "bg-white text-gray-900 shadow-sm"
                    : "text-gray-500 hover:text-gray-800"
                }`}
              >
                All
              </button>
            </div>
          </div>

          {/* Connectors List */}
          <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1 divide-y-0">
            {filteredList.map((connector) => {
              const isSelected = selectedConnector?.id === connector.id;
              return (
                <button
                  key={connector.id}
                  onClick={() => {
                    setSelectedId(connector.id);
                    setPhoneDetail(true);
                  }}
                  className={`w-full flex items-center gap-3 p-3 rounded-2xl transition-all text-left group ${
                    isSelected
                      ? "bg-gray-100/80 shadow-sm"
                      : "hover:bg-gray-50/90"
                  }`}
                >
                  {/* Brand Vector Icon */}
                  <ConnectorIcon id={connector.id} name={connector.name} size={32} />

                  {/* Name & Subtitle */}
                  <div className="flex-1 min-w-0 pr-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-sm text-gray-900 truncate">
                        {connector.name}
                      </span>
                    </div>
                    <p className="text-xs text-gray-400 truncate mt-0.5">
                      {connector.description}
                    </p>
                  </div>

                  {/* Enabled Count Badge & Arrow */}
                  <div className="flex items-center gap-1.5 shrink-0">
                    {connector.connected ? (
                      <span className="text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">Connected</span>
                    ) : !connector.supported && providers.length > 0 ? (
                      <span className="text-[11px] text-gray-500">Coming soon</span>
                    ) : null}
                    <span className="text-gray-300 text-xs font-semibold group-hover:text-gray-400">
                      &gt;
                    </span>
                  </div>
                </button>
              );
            })}

            {filteredList.length === 0 && (
              <div className="py-12 text-center text-xs text-gray-400">
                No connectors found matching &ldquo;{searchQuery}&rdquo;
              </div>
            )}
          </div>
        </div>

        {/* ================= RIGHT DETAIL & TOOLS PANEL ================= */}
        <div className={`${phoneDetail ? "flex" : "hidden md:flex"} flex-1 min-w-0 flex-col bg-white overflow-hidden`}>
          {/* Top Header */}
          <div className="px-4 md:px-8 py-5 border-b border-gray-100 flex items-start justify-between gap-3 bg-white shrink-0">
            <div className="flex items-start gap-4 max-w-2xl min-w-0">
              <button type="button" onClick={() => setPhoneDetail(false)} aria-label="All apps" className="md:hidden mt-1 text-gray-600">←</button>
              <ConnectorIcon id={selectedConnector.id} name={selectedConnector.name} size={44} />
              <div>
                <h1 className="text-2xl font-bold text-gray-900 leading-tight">
                  {selectedConnector.name}
                </h1>
                <p className="text-xs text-gray-500 mt-1 leading-relaxed max-w-xl">
                  {selectedConnector.connected && selectedConnector.account
                    ? `Connected as ${selectedConnector.account}`
                    : selectedConnector.description}
                </p>
              </div>
            </div>

            {/* Actions: Connect / Disconnect + Close Button */}
            <div className="flex items-center gap-3 shrink-0">
              {selectedConnector.connected && (
                <button
                  onClick={handleDisconnect}
                  disabled={connecting}
                  className="px-5 py-1.5 rounded-full border border-gray-300 hover:bg-gray-50 text-gray-700 font-medium text-xs transition-colors disabled:opacity-50"
                >
                  Disconnect
                </button>
              )}

              <button
                onClick={onClose}
                className="w-8 h-8 rounded-full flex items-center justify-center text-gray-400 hover:text-gray-700 hover:bg-gray-100 transition-colors"
                title="Close"
              >
                <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          </div>

          {/* ================= UNCONNECTED EMPTY STATE (Image 1 & 2) ================= */}
          {!selectedConnector.connected && (
            <div className="flex-1 flex flex-col items-center justify-center p-8 text-center bg-white">
              {/* Electric Plug Icon inside circle (Image 2) */}
              <div className="w-20 h-20 rounded-full bg-gray-50 border border-gray-100 flex items-center justify-center mb-5 text-gray-400">
                <svg className="w-9 h-9 text-gray-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 22v-5" />
                  <path d="M9 8V2" />
                  <path d="M15 2v6" />
                  <path d="M18 8v5a6 6 0 0 1-12 0V8z" />
                </svg>
              </div>

              {!provider ? (
                <>
                  <h3 className="text-base font-bold text-gray-900 mb-1.5">{selectedConnector.name} is coming soon</h3>
                  <p className="text-xs text-gray-500 max-w-md leading-relaxed">
                    {providers.length ? `Working today: ${providers.map((p) => p.name).join(", ")}.` : "Loading..."}
                  </p>
                </>
              ) : (
                <form
                  className="w-full max-w-md text-left"
                  onSubmit={(e) => {
                    e.preventDefault();
                    run(() => connectWithToken(provider.id, tokenInput.trim()), `${provider.name} is connected.`);
                  }}
                >
                  <h3 className="text-base font-bold text-gray-900 text-center">Connect {provider.name}</h3>
                  <p className="text-xs text-gray-500 text-center mt-1.5 mb-5 leading-relaxed">
                    Agents can prepare messages and changes here, but nothing leaves Abrazy until you press Approve.
                  </p>
                  {provider.oauth && (
                    <button
                      type="button"
                      disabled={connecting}
                      onClick={() => run(() => connectWithSignIn(provider.id))}
                      className="w-full py-2.5 rounded-full bg-[#00D35A] hover:bg-[#00b84e] text-white font-semibold text-sm disabled:opacity-50"
                    >
                      {connecting ? "Opening..." : `Sign in with ${provider.name}`}
                    </button>
                  )}
                  {provider.oauth && provider.token_label && <p className="text-center text-xs text-gray-400 my-3">or</p>}
                  {provider.token_label && (
                    <>
                      <label className="block text-xs font-semibold text-gray-700">
                        {provider.token_label}
                        <input
                          type="password"
                          autoComplete="off"
                          value={tokenInput}
                          onChange={(e) => setTokenInput(e.target.value)}
                          className="mt-1 w-full px-3.5 py-2 border border-gray-200 rounded-xl outline-none focus:border-[#00D35A] font-mono text-xs"
                        />
                      </label>
                      {provider.token_help && <p className="text-xs text-gray-500 mt-1.5 leading-relaxed">{provider.token_help}</p>}
                      <button
                        type="submit"
                        disabled={connecting || !tokenInput.trim()}
                        className="mt-3 w-full py-2 rounded-full border border-gray-300 text-gray-800 font-semibold text-sm hover:bg-gray-50 disabled:opacity-50"
                      >
                        {connecting ? "Checking..." : "Connect"}
                      </button>
                    </>
                  )}
                  {!provider.oauth && !provider.token_label && (
                    <p className="text-xs text-gray-600 text-center">{provider.token_help || `${provider.name} sign-in is not set up on this server yet.`}</p>
                  )}
                </form>
              )}
              {notice && !notice.ok && <p className="mt-4 text-xs text-red-600 max-w-md">{notice.text}</p>}
            </div>
          )}

          {/* ================= CONNECTED TOOLS STATE (Image 5) ================= */}
          {selectedConnector.connected && (
            <div className="flex-1 flex flex-col overflow-hidden bg-white">
              {/* Available Tools Subheader */}
              <div className="px-8 pt-6 pb-4 flex items-center justify-between shrink-0">
                <div>
                  <h3 className="text-base font-bold text-gray-900 leading-snug">Available tools</h3>
                  <p className="text-xs text-gray-400 mt-0.5">
                    {enabledToolsCount} of {totalToolsCount} enabled
                  </p>
                </div>

                <button
                  onClick={handleToggleAll}
                  className="text-xs font-semibold text-emerald-600 hover:text-emerald-700 transition-colors cursor-pointer"
                >
                  {currentTools.every((t) => t.enabled) ? "Disable all" : "Enable all"}
                </button>
              </div>

              {/* 2-Column Tools Grid */}
              <div className="flex-1 overflow-y-auto px-8 pb-4">
                {loadingTools ? (
                  <div className="py-20 text-center text-xs text-gray-400">Loading tools...</div>
                ) : (
                  <div className="grid sm:grid-cols-2 gap-4">
                    {currentTools.map((tool) => {
                      return (
                        <div
                          key={tool.id}
                          onClick={() => handleToggleTool(tool.id)}
                          className={`rounded-2xl p-4 transition-all cursor-pointer select-none border text-left flex flex-col justify-between ${
                            tool.enabled
                              ? "border-emerald-500 bg-white ring-1 ring-emerald-500/20 shadow-sm"
                              : "border-gray-200 bg-white hover:border-gray-300"
                          }`}
                        >
                          <div>
                            {/* Checkmark and Title Row */}
                            <div className="flex items-start gap-3">
                              {tool.enabled ? (
                                <div className="w-5 h-5 rounded-full bg-[#00D35A] flex items-center justify-center text-white shrink-0 mt-0.5">
                                  <svg className="w-3.5 h-3.5" viewBox="0 0 20 20" fill="currentColor">
                                    <path fillRule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clipRule="evenodd" />
                                  </svg>
                                </div>
                              ) : (
                                <div className="w-5 h-5 rounded-full border-2 border-gray-300 shrink-0 mt-0.5" />
                              )}

                              <h4 className="font-bold text-sm text-gray-900 leading-snug">
                                {ACTION_NAMES[tool.id] ?? tool.name}
                              </h4>
                            </div>

                            {/* Description */}
                            <p className="text-xs text-gray-500 mt-2 line-clamp-3 leading-relaxed pl-8">
                              {tool.description}
                            </p>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Bottom Footer (Sticky) */}
              <div className="px-8 py-3.5 border-t border-gray-100 bg-white flex items-center justify-between shrink-0">
                <div className="flex items-center gap-2">
                  <p className="text-xs text-gray-400">
                    Choose what agents may use, then save.
                  </p>
                  {notice && <span className={`text-xs font-semibold ${notice.ok ? "text-emerald-700" : "text-red-600"}`}>{notice.text}</span>}
                </div>

                <button
                  onClick={handleSaveDone}
                  disabled={isSaving}
                  className="bg-[#00D35A] hover:bg-[#00b84e] text-white px-7 py-2 rounded-full font-semibold text-sm shadow-sm transition-transform active:scale-95 disabled:opacity-50"
                >
                  {isSaving ? "Saving..." : "Save"}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
