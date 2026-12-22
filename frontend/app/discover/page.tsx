"use client";
import React, { useState, useRef, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import NavigationRail from "@/components/NavigationRail";
import AgentAvatar from "@/components/AgentAvatar";
import GroupCreationModal from "@/components/GroupCreationModal";
import { api, token, type AgentInfo, type TeamTemplate } from "@/lib/api";
import { Shield, Coins, Video, Zap, Bot, Search, Plus, Sparkles, Check, Trash2, ArrowRight, Award, Compass } from "lucide-react";

const AVATAR_PRESETS = [
  "https://api.dicebear.com/7.x/notionists/svg?seed=bookkeeper&backgroundColor=fef3c7",
  "https://api.dicebear.com/7.x/notionists/svg?seed=finance&backgroundColor=ffe4e6",
  "https://api.dicebear.com/7.x/adventurer/svg?seed=eventfinder&backgroundColor=fef3c7",
  "https://api.dicebear.com/7.x/lorelei/svg?seed=customerservice&backgroundColor=d1fae5",
  "https://api.dicebear.com/7.x/bottts/svg?seed=threatintel&backgroundColor=f3e8ff",
  "https://api.dicebear.com/7.x/adventurer/svg?seed=videoopt&backgroundColor=ffe4e6",
  "https://api.dicebear.com/7.x/lorelei/svg?seed=brandguardian&backgroundColor=e0e7ff",
  "https://api.dicebear.com/7.x/bottts/svg?seed=secops&backgroundColor=fef3c7",
];

const TOOLS = [
  { id: "web_search", label: "Search the web" },
  { id: "read_url", label: "Read web pages" },
  { id: "image_generate", label: "Make images" },
];

function DiscoverPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialTab = searchParams ? searchParams.get("tab") : "agents";

  const [activeMainTab, setActiveMainTab] = useState<"agents" | "teams">(
    initialTab === "teams" ? "teams" : "agents"
  );
  const [sourceFilter, setSourceFilter] = useState<"official" | "custom">("official");
  const [selectedCategory, setSelectedCategory] = useState<string>("All");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // Create Agent Modal state
  const [showCreateAgentModal, setShowCreateAgentModal] = useState(false);
  const [newAgentName, setNewAgentName] = useState("");
  const [newAgentCategory, setNewAgentCategory] = useState("Engineering");
  const [newAgentDescription, setNewAgentDescription] = useState("");
  const [newAgentAvatar, setNewAgentAvatar] = useState(AVATAR_PRESETS[0]);
  const [newAgentSystemPrompt, setNewAgentSystemPrompt] = useState("");
  const [newAgentTools, setNewAgentTools] = useState<string[]>(TOOLS.map((t) => t.id));
  const [isSubmittingAgent, setIsSubmittingAgent] = useState(false);
  const [createError, setCreateError] = useState("");

  const [officialAgents, setOfficialAgents] = useState<AgentInfo[]>([]);
  const [customAgents, setCustomAgents] = useState<AgentInfo[]>([]);
  const [agentTeams, setAgentTeams] = useState<TeamTemplate[]>([]);
  const [loadError, setLoadError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [showGroup, setShowGroup] = useState(false);
  const [startingTeam, setStartingTeam] = useState("");

  // Category horizontal scroll ref
  const categoryScrollRef = useRef<HTMLDivElement>(null);

  const categories = [
    "All",
    "Content Creation",
    "Customer Support",
    "Data Analysis",
    "Design",
    "Education",
    "Engineering",
    "Finance",
    "IT & Security",
    "Investment",
    "Legal",
    "Life",
    "Marketing",
    "Operations",
  ];

  const load = async () => {
    setLoadError("");
    try {
      const [official, mine, teams] = await Promise.all([
        api.listAgents(true),
        token() ? api.listAgents(false) : Promise.resolve([]),
        api.teamTemplates(),
      ]);
      setOfficialAgents([...official].sort((x, y) => x.name.localeCompare(y.name)));
      setCustomAgents(mine);
      setAgentTeams(teams);
    } catch (e: any) {
      setLoadError(e.message);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  /** Creating and chatting need an account */
  const needsLogin = () => {
    if (token()) return false;
    router.push("/auth/login?next=/discover");
    return true;
  };

  const handleDeleteAgent = async (agent: AgentInfo) => {
    if (!confirm(`Delete "${agent.name}"? This cannot be undone.`)) return;
    try {
      await api.deleteAgent(agent.id);
      setCustomAgents((prev) => prev.filter((a) => a.id !== agent.id));
      showToast(`"${agent.name}" was deleted`);
    } catch (e: any) {
      showToast(e.message);
    }
  };

  const startTeam = async (team: TeamTemplate) => {
    if (needsLogin()) return;
    setStartingTeam(team.id);
    try {
      const conv = await api.createConversation({ title: team.name, is_group: true, member_agent_ids: team.members.map((m) => m.id) });
      router.push(`/chat?conversationId=${conv.id}`);
    } catch (e: any) {
      showToast(e.message);
      setStartingTeam("");
    }
  };

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3200);
  };

  const handleOpenChat = (agent: AgentInfo) => {
    if (needsLogin()) return;
    router.push(`/chat?agentId=${encodeURIComponent(agent.id)}&agentName=${encodeURIComponent(agent.name)}`);
  };

  const handleCreateAgentSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmittingAgent(true);
    setCreateError("");
    try {
      const made = await api.createAgent({
        name: newAgentName.trim(),
        category: newAgentCategory,
        description: newAgentDescription.trim(),
        system_prompt: newAgentSystemPrompt.trim(),
        avatar: newAgentAvatar,
        tools: newAgentTools,
      });
      setCustomAgents((prev) => [made, ...prev]);
      setShowCreateAgentModal(false);
      setNewAgentName("");
      setNewAgentDescription("");
      setNewAgentSystemPrompt("");
      setSourceFilter("custom");
      setSelectedCategory("All");
      showToast(`"${made.name}" is ready`);
    } catch (e: any) {
      setCreateError(e.message);
    } finally {
      setIsSubmittingAgent(false);
    }
  };

  // Scroll category bar horizontally
  const handleScrollCategories = (direction: "left" | "right") => {
    if (categoryScrollRef.current) {
      const scrollAmount = direction === "right" ? 220 : -220;
      categoryScrollRef.current.scrollBy({ left: scrollAmount, behavior: "smooth" });
    }
  };

  // Filtered Agents List
  const activeAgentPool = sourceFilter === "official" ? officialAgents : customAgents;
  const filteredAgents = activeAgentPool.filter((agent) => {
    const matchesCategory = selectedCategory === "All" || agent.category === selectedCategory;
    const matchesSearch =
      searchQuery === "" ||
      agent.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      agent.description.toLowerCase().includes(searchQuery.toLowerCase()) ||
      agent.tags.some((t) => t.toLowerCase().includes(searchQuery.toLowerCase()));
    return matchesCategory && matchesSearch;
  });

  return (
    <div className="flex h-screen bg-[#fafbfa] overflow-hidden font-sans select-none">
      {/* 1. Left Navigation Rail */}
      <NavigationRail />

      {/* 2. Main Page Content */}
      <div className="flex-1 flex flex-col overflow-hidden bg-white">
        {/* Toast Notification */}
        {toastMessage && (
          <div className="fixed top-6 left-1/2 -translate-x-1/2 z-50 bg-slate-900 text-white text-xs font-semibold px-5 py-2.5 rounded-full shadow-2xl animate-fade-in flex items-center gap-2">
            <span>{toastMessage}</span>
          </div>
        )}

        {/* Top Header Bar */}
        <div className="px-4 sm:px-8 pt-4 sm:pt-5 pb-3 border-b border-slate-100 flex flex-col-reverse sm:flex-row sm:items-center justify-between gap-4">
          {/* Left: Search input + Create My Own Agent button */}
          <div className="flex items-center gap-3 flex-1 max-w-2xl min-w-0">
            {/* Search Pill */}
            <div className="relative flex-1 max-w-md">
              <svg
                className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
              <input
                type="text"
                placeholder={activeMainTab === "agents" ? "Search agents..." : "Search agent teams..."}
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-10 pr-4 py-2 bg-slate-100/80 hover:bg-slate-100 focus:bg-white rounded-full text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-[#00D35A] transition"
              />
            </div>

            {/* Create My Own Agent Button */}
            <button
              onClick={() => needsLogin() || setShowCreateAgentModal(true)}
              className="bg-[#00D35A] hover:bg-[#00be51] text-white font-medium px-5 py-2 rounded-full text-xs flex items-center gap-1.5 shadow-xs transition active:scale-95 flex-shrink-0"
            >
              <span className="text-sm font-bold leading-none">+</span>
              <span><span className="hidden sm:inline">Create My Own Agent</span><span className="sm:hidden">New</span></span>
            </button>
          </div>

          {/* Right: Top Tabs (Agents | Agent Teams) */}
          <div className="flex items-center gap-6">
            <button
              onClick={() => setActiveMainTab("agents")}
              className={`text-sm pb-1 transition relative ${
                activeMainTab === "agents"
                  ? "font-bold text-slate-900 border-b-2 border-[#00D35A]"
                  : "font-medium text-slate-500 hover:text-slate-800"
              }`}
            >
              Agents
            </button>
            <button
              onClick={() => setActiveMainTab("teams")}
              className={`text-sm pb-1 transition relative ${
                activeMainTab === "teams"
                  ? "font-bold text-slate-900 border-b-2 border-[#00D35A]"
                  : "font-medium text-slate-500 hover:text-slate-800"
              }`}
            >
              Agent Teams
            </button>
          </div>
        </div>

        {/* Secondary Sub-Tabs: "ready-made" and "mine" */}
        {activeMainTab === "agents" && (
          <div className="px-4 sm:px-8 pt-4 pb-2 flex items-center gap-2.5">
            <button
              onClick={() => setSourceFilter("official")}
              className={`px-4 py-1.5 rounded-full text-xs font-semibold transition active:scale-95 ${
                sourceFilter === "official"
                  ? "bg-[#00D35A] text-white shadow-xs"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              By Abrazy AI
            </button>
            <button
              onClick={() => setSourceFilter("custom")}
              className={`px-4 py-1.5 rounded-full text-xs font-semibold transition active:scale-95 flex items-center gap-1.5 ${
                sourceFilter === "custom"
                  ? "bg-[#00D35A] text-white shadow-xs"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              <span>My Custom Agents</span>
              <span
                className={`text-[10px] px-1.5 py-0.2 rounded-full ${
                  sourceFilter === "custom" ? "bg-white/30 text-white" : "bg-slate-200 text-slate-700"
                }`}
              >
                {customAgents.length}
              </span>
            </button>
          </div>
        )}

        {/* Horizontal Category Filter Chips */}
        {activeMainTab === "agents" && (
          <div className="px-4 sm:px-8 py-2 relative flex items-center">
            {/* Scrollable Container */}
            <div
              ref={categoryScrollRef}
              className="flex items-center gap-2 overflow-x-auto no-scrollbar scroll-smooth pr-10 py-1"
              style={{ scrollbarWidth: "none", msOverflowStyle: "none" }}
            >
              {categories.map((category) => {
                const isSelected = selectedCategory === category;
                return (
                  <button
                    key={category}
                    onClick={() => setSelectedCategory(category)}
                    className={`px-3.5 py-1.5 rounded-full text-xs whitespace-nowrap transition active:scale-95 ${
                      isSelected
                        ? "bg-[#00D35A] text-white font-medium shadow-xs"
                        : "bg-slate-100 hover:bg-slate-200/80 text-slate-700 font-normal"
                    }`}
                  >
                    {category}
                  </button>
                );
              })}
            </div>

            {/* Right Scroll Arrow Chevron Button */}
            <button
              onClick={() => handleScrollCategories("right")}
              className="absolute right-8 top-1/2 -translate-y-1/2 w-7 h-7 rounded-full bg-white border border-slate-200 shadow-sm flex items-center justify-center text-slate-500 hover:text-slate-800 hover:bg-slate-50 transition z-10"
              title="Scroll categories"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M9 5l7 7-7 7" />
              </svg>
            </button>
          </div>
        )}

        {/* Main Content Area (Agents Grid / Teams Grid) */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-8 py-4">
          {activeMainTab === "agents" ? (
            <>
              {loadError ? (
                <div className="text-center py-16 text-sm text-red-700">
                  {loadError}{" "}
                  <button type="button" onClick={load} className="font-semibold underline">Try again</button>
                </div>
              ) : isLoading ? (
                <p className="text-center py-16 text-sm text-slate-500">Loading agents...</p>
              ) : filteredAgents.length === 0 ? (
                <div className="text-center py-16">
                  <div className="w-16 h-16 rounded-full bg-slate-100 flex items-center justify-center text-3xl mx-auto mb-3">
                    🔍
                  </div>
                  <h3 className="font-bold text-slate-800 text-sm">No agents found</h3>
                  <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                    Try adjusting your search query or category filter, or click &quot;Create My Own Agent&quot; to build a custom assistant.
                  </p>
                  <button
                    onClick={() => {
                      setSelectedCategory("All");
                      setSearchQuery("");
                    }}
                    className="mt-4 px-4 py-1.5 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold"
                  >
                    Clear Filters
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 xl:gap-6 pb-14">
                  {filteredAgents.map((agent) => (
                    <div
                      key={agent.id}
                      className="bg-white rounded-3xl sm:rounded-full border border-slate-200/90 px-4 sm:px-6 py-3.5 shadow-[0_2px_10px_rgba(0,0,0,0.02)] hover:shadow-[0_8px_24px_rgba(0,0,0,0.06)] hover:border-slate-300 transition-all flex items-center justify-between gap-4 group"
                    >
                      {/* Left: Avatar with pastel circle */}
                      <div className="relative flex-shrink-0">
                        <AgentAvatar avatar={agent.avatar} className="w-12 h-12 text-2xl bg-emerald-50" />
                        {/* Little badge icon at bottom right of avatar */}
                        <div className="absolute -bottom-0.5 -right-0.5 w-4 h-4 bg-white rounded-full border border-slate-200 flex items-center justify-center shadow-xs">
                          {agent.category === "IT & Security" ? (
                            <Shield className="w-2.5 h-2.5 text-indigo-600" />
                          ) : agent.category === "Finance" ? (
                            <Coins className="w-2.5 h-2.5 text-amber-600" />
                          ) : agent.category === "Content Creation" ? (
                            <Video className="w-2.5 h-2.5 text-rose-600" />
                          ) : (
                            <Zap className="w-2.5 h-2.5 text-emerald-600" />
                          )}
                        </div>
                      </div>

                      {/* Middle: Agent Title & 2-Line Description */}
                      <div className="flex-1 min-w-0 pr-1">
                        <h3 className="font-bold text-slate-900 text-sm sm:truncate group-hover:text-emerald-700 transition">
                          {agent.name}
                        </h3>
                        <p className="text-xs text-slate-500 line-clamp-2 leading-relaxed mt-0.5">
                          {agent.description}
                        </p>
                      </div>

                      {/* Right: Action Buttons (Delete for custom + Green Chat Button) */}
                      <div className="flex items-center gap-2 flex-shrink-0">
                        {!agent.is_official && (
                          <button
                            onClick={() => handleDeleteAgent(agent)}
                            className="w-8 h-8 rounded-full border border-slate-200 text-slate-400 hover:text-red-500 hover:border-red-200 hover:bg-red-50 flex items-center justify-center text-xs transition"
                            title={`Delete ${agent.name}`}
                          >
                            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                          </button>
                        )}
                        <button
                          onClick={() => handleOpenChat(agent)}
                          className="bg-[#00D35A] hover:bg-[#00be51] text-white text-xs font-semibold px-5 py-2 rounded-full transition shadow-xs active:scale-95 flex items-center justify-center"
                          title={`Start chat with ${agent.name}`}
                        >
                          Chat
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          ) : (
            /* Agent Teams View */
            <div className="space-y-4 pb-12">
              <div className="flex items-center justify-between mb-2">
                <p className="text-xs text-slate-500">
                  Ready-made teams. Agents answer one after another and build on each other's work.
                </p>
                <button
                  onClick={() => needsLogin() || setShowGroup(true)}
                  className="bg-[#00D35A] hover:bg-[#00be51] text-white font-medium px-4 py-1.5 rounded-full text-xs shadow-xs"
                >
                  + Create my own team
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5 xl:gap-6">
                {agentTeams.map((team) => (
                  <div
                    key={team.id}
                    className="bg-white rounded-3xl border border-slate-200/80 p-5 shadow-xs hover:shadow-md hover:border-slate-300 transition-all flex flex-col justify-between"
                  >
                    <div>
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[10px] font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200 uppercase tracking-wide">
                          {team.category}
                        </span>
                        <span className="text-xs text-slate-400 font-medium">
                          {team.members.length} agents
                        </span>
                      </div>

                      <h3 className="font-bold text-slate-900 text-sm mb-1.5">{team.name}</h3>
                      <p className="text-xs text-slate-500 line-clamp-2 leading-relaxed mb-4">
                        {team.description}
                      </p>
                    </div>

                    <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                      <div className="flex items-center -space-x-2">
                        {team.members.map((m) => (
                          <span key={m.id} title={m.name}>
                            <AgentAvatar avatar={m.avatar} className="w-8 h-8 bg-slate-100 border-2 border-white" />
                          </span>
                        ))}
                      </div>

                      <button
                        disabled={startingTeam !== ""}
                        onClick={() => startTeam(team)}
                        className="bg-[#00D35A] hover:bg-[#00be51] text-white text-xs font-semibold px-4 py-1.5 rounded-full shadow-xs active:scale-95 transition"
                      >
                        {startingTeam === team.id ? "Opening..." : "Chat with team"}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 3. Create My Own Agent Modal */}
      {showCreateAgentModal && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-xs z-50 flex items-center justify-center p-4 animate-in fade-in">
          <div className="bg-white rounded-3xl max-w-lg w-full p-6 shadow-2xl space-y-4 max-h-[92vh] overflow-y-auto">
            {/* Header */}
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div className="flex items-center gap-2">
                <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center">
                  <Bot className="w-5 h-5 text-[#00D35A]" />
                </div>
                <div>
                  <h3 className="font-bold text-slate-900 text-base">Create My Own Agent</h3>
                  <p className="text-xs text-slate-500">An assistant with your own instructions. Only you can use it.</p>
                </div>
              </div>
              <button
                onClick={() => setShowCreateAgentModal(false)}
                className="w-8 h-8 rounded-full hover:bg-slate-100 text-slate-400 font-bold flex items-center justify-center"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleCreateAgentSubmit} className="space-y-4 text-xs">
              {/* Name */}
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Agent Name *</label>
                <input
                  type="text"
                  placeholder="e.g. Urdu Legal Advisor, Python Code Reviewer"
                  value={newAgentName}
                  onChange={(e) => setNewAgentName(e.target.value)}
                  className="w-full px-3.5 py-2 border border-slate-200 rounded-xl outline-none focus:border-[#00D35A] text-slate-900"
                  required
                />
              </div>

              {/* Category & Avatar Palette */}
              <div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">Category</label>
                  <select
                    value={newAgentCategory}
                    onChange={(e) => setNewAgentCategory(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-200 rounded-xl outline-none focus:border-[#00D35A] text-slate-900 bg-white"
                  >
                    {categories
                      .filter((c) => c !== "All")
                      .map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                  </select>
                </div>
              </div>

              {/* Avatar Selector */}
              <div>
                <label className="block font-semibold text-slate-700 mb-1.5">Picture</label>
                <div className="flex items-center gap-2 overflow-x-auto pb-1">
                  {AVATAR_PRESETS.map((presetUrl, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => setNewAgentAvatar(presetUrl)}
                      className={`w-10 h-10 rounded-full overflow-hidden border-2 transition-all flex-shrink-0 ${
                        newAgentAvatar === presetUrl
                          ? "border-[#00D35A] ring-2 ring-emerald-300/50 scale-105"
                          : "border-slate-200 hover:border-slate-300 opacity-80 hover:opacity-100"
                      }`}
                    >
                      <img src={presetUrl} alt="Avatar Preset" className="w-full h-full object-cover" />
                    </button>
                  ))}
                </div>
              </div>

              {/* Description */}
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Short description</label>
                <textarea
                  rows={2}
                  placeholder="Short 1-2 sentence description of what this agent does..."
                  value={newAgentDescription}
                  onChange={(e) => setNewAgentDescription(e.target.value)}
                  className="w-full px-3.5 py-2 border border-slate-200 rounded-xl outline-none focus:border-[#00D35A] text-slate-900 resize-none"
                />
              </div>

              {/* System Instructions */}
              <div>
                <label className="block font-semibold text-slate-700 mb-1">
                  Instructions
                </label>
                <textarea
                  rows={3}
                  placeholder="How should it work? E.g. You help my shop customers in Roman Urdu. Keep answers under 5 lines."
                  value={newAgentSystemPrompt}
                  onChange={(e) => setNewAgentSystemPrompt(e.target.value)}
                  className="w-full px-3.5 py-2 border border-slate-200 rounded-xl outline-none focus:border-[#00D35A] text-slate-900 resize-none font-mono text-[11px]"
                />
              </div>

              {/* Tools Enablement */}
              <div>
                <span className="block font-semibold text-slate-700 mb-1.5">What it may use</span>
                <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-600">
                  {TOOLS.map((t) => (
                    <label key={t.id} className="flex items-center gap-2 p-2 rounded-lg border border-slate-200 cursor-pointer hover:bg-slate-50">
                      <input
                        type="checkbox"
                        checked={newAgentTools.includes(t.id)}
                        disabled={newAgentTools.length === 1 && newAgentTools[0] === t.id}
                        onChange={() => setNewAgentTools((p) => (p.includes(t.id) ? p.filter((x) => x !== t.id) : [...p, t.id]))}
                        className="accent-[#00D35A]"
                      />
                      <span>{t.label}</span>
                    </label>
                  ))}
                </div>
                <p className="text-[11px] text-slate-500 mt-1.5">It can also prepare messages in apps you have connected. You approve each one.</p>
              </div>

              {/* Action Buttons */}
              {createError && <p className="text-red-600">{createError}</p>}
              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowCreateAgentModal(false)}
                  className="px-4 py-2 rounded-xl text-slate-600 hover:bg-slate-100 font-semibold"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isSubmittingAgent}
                  className="px-5 py-2 rounded-xl bg-[#00D35A] hover:bg-[#00be51] text-white font-bold shadow-xs active:scale-95 transition flex items-center gap-1.5"
                >
                  {isSubmittingAgent ? "Creating..." : "Create Agent"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
      <GroupCreationModal isOpen={showGroup} onClose={() => setShowGroup(false)} onGroupCreated={(c) => router.push(`/chat?conversationId=${c.id}`)} />
    </div>
  );
}

export default function DiscoverPage() {
  return (
    <Suspense fallback={<div className="flex h-screen items-center justify-center bg-slate-50 text-slate-400">Loading Discover...</div>}>
      <DiscoverPageContent />
    </Suspense>
  );
}
