"use client";
import React, { useState, useRef, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import NavigationRail from "@/components/NavigationRail";
import WhatsAppWallpaper from "@/components/WhatsAppWallpaper";
import ActionHubModal from "@/components/ActionHubModal";
import SkillLibraryModal from "@/components/SkillLibraryModal";
import ConnectorsModal from "@/components/ConnectorsModal";
import GroupCreationModal from "@/components/GroupCreationModal";
import SearchMediaDrawer from "@/components/SearchMediaDrawer";
import ChatHeaderFlyout from "@/components/ChatHeaderFlyout";
import ActionCard from "@/components/ActionCard";
import AgentAvatar from "@/components/AgentAvatar";
import Markdown from "@/components/Markdown";
import { api, errorText, token, type AgentInfo } from "@/lib/api";
import { GroqLogo, GeminiLogo, OpenAILogo, ClaudeLogo } from "@/components/BrandLogos";
import { Users, Search, Image as ImageIcon, Globe, Cpu, Sparkles, BrainCircuit, Check, Zap, FileText } from "lucide-react";

interface Message {
  id: string;
  role: "user" | "assistant" | "peer" | "agent";
  content: string;
  timestamp: string;
  senderName?: string;
  senderAvatar?: string;
  senderId?: string;
  artifacts?: any[];
  /** Something went wrong: shown as an error, with the message to send again */
  failed?: { retry: string };
}

interface ModelOption {
  id: string;
  name: string;
  provider: string;
  ready: boolean;
}

const KEY_NAMES: Record<string, string> = {
  groq: "groq_api_key",
  gemini: "gemini_api_key",
  openai: "openai_api_key",
  anthropic: "anthropic_api_key",
};
const ownKey = (provider: string) => (KEY_NAMES[provider] && localStorage.getItem(KEY_NAMES[provider])) || undefined;
const clock = (d: Date = new Date()) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const TEXT_FILE = /\.(txt|md|csv|tsv|json|ya?ml|xml|html?|css|jsx?|tsx?|py|java|c|cpp|h|go|rs|rb|php|sql|sh|log|ini|toml)$/i;
const MAX_FILE_CHARS = 15000;

interface ChatItem {
  id: string;
  type: "agent" | "peer";
  name: string;
  avatar: string;
  lastMessage: string;
  timestamp: string;
  status: "online" | "offline";
  is_group?: boolean;
  member_agent_ids?: string[];
}

function ModelLogo({ provider }: { provider?: string }) {
  const cls = "w-3.5 h-3.5 flex-shrink-0";
  if (provider === "groq") return <GroqLogo className={cls} />;
  if (provider === "gemini") return <GeminiLogo className={cls} />;
  if (provider === "openai") return <OpenAILogo className={`${cls} text-slate-800`} />;
  if (provider === "anthropic") return <ClaudeLogo className={cls} />;
  return <Cpu className={`${cls} text-blue-600`} />;
}

function ChatPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const agentIdParam = searchParams ? searchParams.get("agentId") : null;
  const agentNameParam = searchParams ? searchParams.get("agentName") : null;
  const conversationIdParam = searchParams ? searchParams.get("conversationId") : null;

  const fileInputRef = useRef<HTMLInputElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Active chat state
  const [selectedChatId, setSelectedChatId] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [filterType, setFilterType] = useState<"all" | "agents" | "peers">("all");
  const [showFilterMenu, setShowFilterMenu] = useState(false);
  const [messageInput, setMessageInput] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [models, setModels] = useState<ModelOption[]>([]);
  const [modelId, setModelId] = useState<string>("auto");
  const [showModeDropdown, setShowModeDropdown] = useState(false);
  const [activeToolStatus, setActiveToolStatus] = useState<{ tool: string; label: string } | null>(null);
  const [showEmojiPicker, setShowEmojiPicker] = useState(false);
  const [showPromptTemplates, setShowPromptTemplates] = useState(false);
  const [isRecordingVoice, setIsRecordingVoice] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const recognitionRef = useRef<any>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Modals & Drawers
  const [showChatOptions, setShowChatOptions] = useState(false);
  const [showConnectors, setShowConnectors] = useState(false);
  const [showSearchDrawer, setShowSearchDrawer] = useState(false);
  const [showSkillLibrary, setShowSkillLibrary] = useState(false);
  const [showActionHub, setShowActionHub] = useState(false);
  const [showGroupCreation, setShowGroupCreation] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const [chatItems, setChatItems] = useState<ChatItem[]>([]);
  const [messagesByChat, setMessagesByChat] = useState<Record<string, Message[]>>({});
  const [loadError, setLoadError] = useState("");
  const [phoneView, setPhoneView] = useState<"list" | "chat">("list"); // small screens show one at a time
  const [agents, setAgents] = useState<AgentInfo[]>([]);

  const selectedChat = chatItems.find((c) => c.id === selectedChatId) || chatItems[0] || {
    id: "", type: "agent" as const, name: "AI Assistant", avatar: "🤖", lastMessage: "", timestamp: "", status: "online" as const,
  };
  const currentMessages = messagesByChat[selectedChatId] || [];
  const members = (selectedChat.is_group && selectedChat.member_agent_ids || [])
    .map((id) => agents.find((a) => a.id === id)).filter((a): a is AgentInfo => !!a);

  // No account, no chats: send visitors to log in
  useEffect(() => {
    if (!token()) router.replace("/auth/login?next=/chat");
    api.models().then((m) => setModels(m.models.map((x) => ({ ...x, ready: x.available || !!ownKey(x.provider) })))).catch(() => {});
  }, [router]);

  const toChatItem = (c: any): ChatItem => ({
    id: c.id,
    type: c.is_group ? "peer" : "agent",
    name: c.title || c.agent_name || "AI Agent",
    avatar: c.is_group ? "👥" : c.agent_avatar || "🤖",
    lastMessage: c.last_message?.content || "",
    timestamp: clock(new Date(c.last_message?.created_at || c.updated_at)),
    status: "online",
    is_group: c.is_group,
    member_agent_ids: c.member_agent_ids || [],
  });

  // Load the user's conversations, and open the one the link asks for
  const loading = useRef(false);
  useEffect(() => {
    if (!token() || loading.current) return;
    loading.current = true;
    (async () => {
      try {
        const convs = await api.listConversations();
        let open = convs[0];
        if (conversationIdParam) {
          open = convs.find((c) => c.id === conversationIdParam) || (await api.getConversation(conversationIdParam));
        } else if (agentIdParam) {
          open = convs.find((c) => c.agent_id === agentIdParam && !c.is_group)
            || (await api.createConversation({ title: agentNameParam || undefined, agent_id: agentIdParam }));
        } else if (!open) {
          open = await api.createConversation({ title: "My AI Assistant" });
        }
        const all = convs.some((c) => c.id === open.id) ? convs : [open, ...convs];
        setChatItems(all.map(toChatItem));
        setSelectedChatId(open.id);
        setLoadError("");
        if (conversationIdParam || agentIdParam) setPhoneView("chat");
        if (conversationIdParam || agentIdParam) window.history.replaceState(null, "", "/chat"); // reloading must not start another chat
      } catch (err) {
        setLoadError((err as Error).message || "Could not load your chats.");
      } finally {
        loading.current = false;
      }
    })();
    api.listAgents().then(setAgents).catch(() => {});
  }, [agentIdParam, agentNameParam, conversationIdParam]);

  // Load complete message history for active conversation from database
  useEffect(() => {
    if (!selectedChatId) return;

    async function loadMessages() {
      try {
        const msgs = await api.listMessages(selectedChatId);
        if (msgs && msgs.length > 0) {
          const mappedMsgs: Message[] = msgs.map((m: any) => ({
            id: m.id,
            role: m.sender_type === "user" ? "user" : "assistant",
            content: m.content,
            senderName: m.sender_name,
            senderId: m.sender_id,
            timestamp: new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            artifacts: m.artifacts,
          }));
          setMessagesByChat((prev) => ({
            ...prev,
            [selectedChatId]: mappedMsgs,
          }));
        }
      } catch (err) {
        setLoadError((err as Error).message || "Could not load this chat.");
      }
    }

    loadMessages();
  }, [selectedChatId]);

  // Back from connecting an app
  useEffect(() => {
    const app = searchParams?.get("connected");
    if (!app) return;
    showToast(`${app[0].toUpperCase()}${app.slice(1)} is connected. Your agents can use it now.`);
    window.history.replaceState(null, "", "/chat");
  }, [searchParams]);

  // Load pending automation prompt if redirected from /automations
  useEffect(() => {
    if (typeof window !== "undefined") {
      const pendingTask = localStorage.getItem("pending_agent_task");
      if (pendingTask) {
        setMessageInput(pendingTask);
        localStorage.removeItem("pending_agent_task");
      }
    }
  }, []);

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3000);
  };

  const chatContainerRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    if (chatContainerRef.current) {
      chatContainerRef.current.scrollTop = chatContainerRef.current.scrollHeight;
    }
  };

  useEffect(() => {
    scrollToBottom();
  }, [currentMessages, isTyping]);

  // How long the microphone has been listening
  useEffect(() => {
    let recTimer: NodeJS.Timeout;
    if (isRecordingVoice) {
      recTimer = setInterval(() => {
        setRecordingSeconds((prev) => prev + 1);
      }, 1000);
    } else {
      setRecordingSeconds(0);
    }
    return () => clearInterval(recTimer);
  }, [isRecordingVoice]);

  // Format seconds to mm:ss
  const formatTime = (secs: number) => {
    const mins = Math.floor(secs / 60);
    const remainder = secs % 60;
    return `${mins}:${remainder < 10 ? "0" : ""}${remainder}`;
  };

  // Send message
  const handleSendMessage = async (textToSend?: string) => {
    const text = (textToSend || messageInput).trim();
    if (!text || isTyping) return;
    recognitionRef.current?.stop();
    setMessageInput("");
    setShowEmojiPicker(false);
    setShowPromptTemplates(false);

    const newMsg: Message = {
      id: Date.now().toString(),
      role: "user",
      content: text,
      timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    };

    setMessagesByChat((prev) => ({
      ...prev,
      [selectedChatId]: [...(prev[selectedChatId] || []), newMsg],
    }));

    // Update snippet in chat list
    setChatItems((prev) =>
      prev.map((c) =>
        c.id === selectedChatId
          ? {
              ...c,
              lastMessage: text.slice(0, 36) + (text.length > 36 ? "..." : ""),
              timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
            }
          : c
      )
    );

    // Stream the reply
    setIsTyping(true);
    const chatId = selectedChatId;
    const chosen = models.find((m) => m.id === modelId);
    const abort = new AbortController();
    abortRef.current = abort;

    let replyId: string | null = null;
    const patch = (change: (m: Message) => Message) => {
      const id = replyId; // React applies this later, when replyId may already belong to the next agent
      setMessagesByChat((prev) => ({ ...prev, [chatId]: (prev[chatId] || []).map((m) => (m.id === id ? change(m) : m)) }));
    };
    const startReply = (name?: string, avatar?: string) => {
      const id = `reply_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      replyId = id;
      setMessagesByChat((prev) => ({
        ...prev,
        [chatId]: [...(prev[chatId] || []), {
          id, role: "assistant", senderName: name || selectedChat.name, senderAvatar: avatar || selectedChat.avatar,
          content: "", timestamp: clock(),
        }],
      }));
    };
    const showFailure = (reason: string) => {
      if (!replyId) startReply();
      patch((m) => ({ ...m, content: m.content ? `${m.content}\n\n${reason}` : reason, failed: { retry: text } }));
    };

    try {
      const response = await api.chat({
        conversation_id: chatId || undefined,
        agent_name: selectedChat.name,
        message: text,
        provider: chosen?.provider,
        model: chosen?.id,
        api_key: chosen ? ownKey(chosen.provider) : undefined,
      }, abort.signal);
      if (!response.ok || !response.body) throw new Error(await errorText(response));

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let finished = false;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          if (!line.startsWith("data:")) continue;
          const data = JSON.parse(line.slice(5));
          if (data.type === "agent_start") startReply(data.agent_name, data.avatar);
          else if (data.type === "delta") {
            if (!replyId) startReply(data.agent_name, data.avatar);
            patch((m) => ({ ...m, content: m.content + data.delta }));
          } else if (data.type === "tool_start") {
            const labels: Record<string, string> = {
              web_search: `Searching the web: "${data.args?.query || ""}"`,
              image_generate: `Making an image: "${data.args?.prompt || ""}"`,
              read_url: `Reading ${data.args?.url || "a page"}`,
              send_email: "Preparing an email for your approval",
              post_slack: "Preparing a Slack message for your approval",
              notion_write: "Preparing a Notion page for your approval",
              github_create_issue: "Preparing a GitHub issue for your approval",
              github_list_issues: "Reading GitHub issues",
            };
            setActiveToolStatus({ tool: data.tool, label: labels[data.tool] || `Using ${data.tool}` });
          } else if (data.type === "tool_done") setActiveToolStatus(null);
          else if (data.type === "artifact") patch((m) => ({ ...m, artifacts: [...(m.artifacts || []), data.artifact] }));
          else if (data.type === "error") showFailure(data.message);
          else if (data.type === "agent_done") replyId = null;
          else if (data.done) finished = true;
        }
      }
      if (!finished) showFailure("The connection was lost before the answer was complete.");
    } catch (err) {
      if (!abort.signal.aborted) {
        const offline = err instanceof TypeError;
        showFailure(offline ? "Could not reach the server. Check your internet connection and try again." : (err as Error).message);
      }
    } finally {
      abortRef.current = null;
      setActiveToolStatus(null);
      setIsTyping(false);
    }
  };

  // Action hub: put a starting point in the message box
  const handleActionSelect = (actionId: string) => {
    const starters: Record<string, string> = {
      table_template: "| Feature | Status | Priority |\n| :--- | :--- | :--- |\n|  |  |  |",
      diagram_template: "Draw a mermaid diagram of: ",
      web_search: "Search the web for: ",
      calculator: "Calculate: ",
      translator: "Translate this into Urdu: ",
      code_template: "```\n\n```",
      markdown_template: "# Title\n\n## Goals\n- \n\n## Plan\n",
    };
    if (actionId === "upload_file") return fileInputRef.current?.click();
    if (actionId === "record_audio") return handleToggleVoice();
    if (starters[actionId]) {
      setMessageInput(starters[actionId]);
      textareaRef.current?.focus();
    }
  };

  // Voice typing with the browser's own speech recognition
  const handleToggleVoice = () => {
    if (isRecordingVoice) {
      recognitionRef.current?.stop();
      return;
    }
    const Recognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!Recognition) {
      showToast("Voice typing is not supported in this browser. Try Chrome or Edge.");
      return;
    }
    const rec = new Recognition();
    const before = messageInput ? `${messageInput} ` : "";
    rec.lang = navigator.language || "en-US";
    rec.interimResults = true;
    rec.continuous = true;
    rec.onresult = (e: any) => setMessageInput(before + Array.from(e.results).map((r: any) => r[0].transcript).join(""));
    rec.onerror = (e: any) => {
      if (e.error !== "aborted" && e.error !== "no-speech") {
        showToast(e.error === "not-allowed" ? "Allow the microphone in your browser to use voice typing." : "Voice typing stopped. Please try again.");
      }
    };
    rec.onend = () => setIsRecordingVoice(false);
    recognitionRef.current = rec;
    rec.start();
    setIsRecordingVoice(true);
  };

  // Text files are read here and added to the message
  const handleFile = async (file: File) => {
    if (!TEXT_FILE.test(file.name) && !file.type.startsWith("text/")) {
      showToast("Only text files can be attached for now (txt, md, csv, json, code).");
      return;
    }
    const content = await file.text();
    const cutOff = content.length > MAX_FILE_CHARS;
    setMessageInput((prev) => `${prev ? `${prev}\n\n` : ""}File: ${file.name}\n\`\`\`\n${content.slice(0, MAX_FILE_CHARS)}\n\`\`\``);
    showToast(cutOff ? `Added the first ${MAX_FILE_CHARS.toLocaleString()} characters of ${file.name}` : `Added ${file.name}`);
    textareaRef.current?.focus();
  };

  const improvePrompt = async () => {
    const draft = messageInput.trim();
    if (!draft) {
      showToast("Write a message first, then I can improve it.");
      return;
    }
    try {
      setMessageInput((await api.improvePrompt(draft)).enhanced_prompt);
    } catch (e: any) {
      showToast(e.message);
    }
  };

  // Filtered chats based on search and tab
  const filteredChatItems = chatItems.filter((chat) => {
    const matchesSearch =
      chat.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      chat.lastMessage.toLowerCase().includes(searchQuery.toLowerCase());
    if (filterType === "agents") return matchesSearch && chat.type === "agent";
    if (filterType === "peers") return matchesSearch && chat.type === "peer";
    return matchesSearch;
  });

  return (
    <div className="flex h-screen bg-white overflow-hidden font-sans select-none">
      {/* 1. Far-Left Navigation Rail (Red Box 1) */}
      <div className={phoneView === "chat" ? "hidden md:block" : ""}>
        <NavigationRail />
      </div>

      {/* 2. Middle Sidebar (Chats & Contacts) */}
      <div className={`${phoneView === "chat" ? "hidden md:flex" : "flex"} flex-1 min-w-0 md:flex-none md:w-[285px] bg-white border-r border-slate-200/90 flex-col z-20`}>
        {/* Search Bar + Green Plus Button */}
        <div className="h-16 px-3.5 flex items-center justify-between gap-2 border-b border-slate-100">
          <div className="flex-1 relative flex items-center">
            <svg
              className="absolute left-3 w-4 h-4 text-slate-400"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
            <input
              type="text"
              placeholder="Search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-2 bg-slate-100/90 rounded-full text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-[#00D35A] transition"
            />
          </div>

          <button
            onClick={() => setShowGroupCreation(true)}
            className="w-8 h-8 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white flex items-center justify-center shadow-xs flex-shrink-0 transition active:scale-95"
            title="New group"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.2} d="M12 6v6m0 0v6m0-6h6m-6 0H6" />
            </svg>
          </button>
        </div>

        {/* Filter Dropdown Label: "Chats · 35 ⌵" */}
        <div className="relative px-3.5 py-2 flex items-center justify-between text-slate-600 text-xs font-semibold border-b border-slate-100/60">
          <button
            onClick={() => setShowFilterMenu(!showFilterMenu)}
            className="flex items-center gap-1.5 hover:text-slate-900 transition"
          >
            <svg className="w-3.5 h-3.5 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
            </svg>
            <span>
              {filterType === "all" ? `Chats · ${chatItems.length}` : filterType === "agents" ? `Agents · ${chatItems.filter((c) => !c.is_group).length}` : `Groups · ${chatItems.filter((c) => c.is_group).length}`}
            </span>
            <svg className="w-3.5 h-3.5 text-slate-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
            </svg>
          </button>

          {showFilterMenu && (
            <div className="absolute top-9 left-3 w-40 bg-white border border-slate-200 rounded-xl shadow-xl py-1 z-40 text-xs animate-in fade-in">
              <button
                onClick={() => {
                  setFilterType("all");
                  setShowFilterMenu(false);
                }}
                className={`w-full text-left px-3 py-1.5 ${filterType === "all" ? "text-[#00D35A] font-bold bg-emerald-50" : "text-slate-700 hover:bg-slate-50"}`}
              >
                All chats
              </button>
              <button
                onClick={() => {
                  setFilterType("agents");
                  setShowFilterMenu(false);
                }}
                className={`w-full text-left px-3 py-1.5 ${filterType === "agents" ? "text-[#00D35A] font-bold bg-emerald-50" : "text-slate-700 hover:bg-slate-50"}`}
              >
                Agents
              </button>
              <button
                onClick={() => {
                  setFilterType("peers");
                  setShowFilterMenu(false);
                }}
                className={`w-full text-left px-3 py-1.5 ${filterType === "peers" ? "text-[#00D35A] font-bold bg-emerald-50" : "text-slate-700 hover:bg-slate-50"}`}
              >
                Groups
              </button>
            </div>
          )}
        </div>

        {/* Scrollable Chat List */}
        <div className="flex-1 overflow-y-auto divide-y divide-slate-100/60 px-1.5 py-1">
          {filteredChatItems.map((chat) => {
            const isSelected = selectedChatId === chat.id;
            return (
              <button
                key={chat.id}
                onClick={() => {
                  setSelectedChatId(chat.id);
                  setPhoneView("chat");
                }}
                className={`w-full px-2.5 py-2.5 flex items-center gap-2.5 text-left transition-all rounded-2xl my-0.5 ${
                  isSelected
                    ? "bg-[#ecfaf0] text-slate-900 shadow-xs"
                    : "hover:bg-slate-50 text-slate-700"
                }`}
              >
                {/* Avatar with Green Dot Badge */}
                <div className="relative flex-shrink-0">
                  <AgentAvatar avatar={chat.avatar} className="w-10 h-10 text-lg bg-white border border-slate-200/90 shadow-xs" />
                </div>

                {/* Chat Title & Last Message Snippet */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-1">
                    <span className={`font-bold text-xs truncate ${isSelected ? "text-slate-900" : "text-slate-800"}`}>
                      {chat.name}
                    </span>
                    <span className="text-[11px] flex-shrink-0 text-slate-400">{chat.timestamp}</span>
                  </div>

                  <p className="mt-0.5 truncate text-[11px] text-slate-500">{chat.lastMessage}</p>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* 3. Main Chat Viewport */}
      <div className={`${phoneView === "list" ? "hidden md:flex" : "flex"} flex-1 min-w-0 flex-col relative overflow-hidden bg-[#eef6ee]`}>
        {/* WhatsApp Pattern Doodle Wallpaper */}
        <WhatsAppWallpaper />

        {/* Toast Notification */}
        {toastMessage && (
          <div className="absolute top-20 left-1/2 -translate-x-1/2 z-50 bg-slate-900 text-white text-xs font-semibold px-4 py-2 rounded-full shadow-2xl animate-fade-in flex items-center gap-2">
            <span>{toastMessage}</span>
          </div>
        )}

        {/* Top Header */}
        <div className="h-16 bg-white/95 backdrop-blur-sm border-b border-slate-200/80 px-4 md:px-6 flex items-center justify-between gap-2 z-10 shadow-xs">
          {/* Left: Avatar + Title */}
          <div className="flex items-center gap-3 min-w-0">
            <button type="button" onClick={() => setPhoneView("list")} aria-label="All chats" className="md:hidden -ml-2 w-8 h-8 rounded-full hover:bg-slate-100 text-slate-600">←</button>
            <div className="relative">
              <AgentAvatar avatar={selectedChat.avatar} className="w-9 h-9 text-lg bg-white border border-slate-200 shadow-xs" />
            </div>

            <div className="flex flex-col min-w-0">
              <div className="flex items-center gap-2">
                <h2 className="font-bold text-slate-900 text-sm truncate">
                  {selectedChat.name}
                </h2>
                {selectedChat.is_group && (
                  <span className="bg-emerald-50 text-emerald-800 text-[10px] font-semibold px-2 py-0.5 rounded-full flex items-center gap-1.5 border border-emerald-200">
                    <Users className="w-3 h-3 text-emerald-700" />
                    <span>{members.length || selectedChat.member_agent_ids?.length} agents</span>
                  </span>
                )}
              </div>
              <span className="text-[11px] text-slate-500 truncate max-w-md">
                {selectedChat.is_group ? members.map((m) => m.name).join(", ") : "AI agent"}
              </span>
            </div>
          </div>

          {/* Right Controls: Invite, Search, Options */}
          <div className="flex items-center gap-3">
            <button
              onClick={() => setShowSearchDrawer(true)}
              className="w-8 h-8 rounded-full flex items-center justify-center text-slate-500 hover:bg-slate-100 transition"
              title="Search Messages"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
            </button>

            <button
              onClick={() => setShowChatOptions(!showChatOptions)}
              className="w-8 h-8 rounded-full flex items-center justify-center text-slate-500 hover:bg-slate-100 transition relative"
              title="Chat Options"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 12h.01M12 12h.01M19 12h.01M6 12a1 1 0 11-2 0 1 1 0 012 0zm7 0a1 1 0 11-2 0 1 1 0 012 0zm7 0a1 1 0 11-2 0 1 1 0 012 0z" />
              </svg>
            </button>
          </div>
        </div>

        {/* Chat Messages Stream */}
        <div ref={chatContainerRef} className="flex-1 overflow-y-auto px-4 md:px-8 py-5 space-y-4 relative z-10">
          {currentMessages.map((msg) => {
            const isUser = msg.role === "user";

            if (isUser) {
              return (
                <div key={msg.id} className="flex justify-end">
                  <div className="bg-[#D4FCD4] border border-[#b8f0b8] rounded-2xl rounded-tr-xs px-4 py-2.5 max-w-xl text-slate-900 text-xs shadow-xs leading-relaxed whitespace-pre-wrap break-words">
                    {msg.content}
                  </div>
                </div>
              );
            }

            // Images come as artifacts; older messages only have a link in the text
            const actions = (msg.artifacts || []).filter((a: any) => a?.type === "action");
            const imgMatch = msg.content.match(/!\[(.*?)\]\((https:\/\/image\.pollinations\.ai\/[^\s\)]+)\)/);
            const images: { url: string; title: string }[] = (msg.artifacts || []).filter((a: any) => a?.type === "image" && a.url?.startsWith("https://"));
            if (images.length === 0 && imgMatch) images.push({ url: imgMatch[2], title: imgMatch[1] });
            const cleanContent = images.length ? msg.content.replace(/!\[(.*?)\]\((https:\/\/[^\s\)]+)\)/g, "").trim() : msg.content;
            if (!cleanContent && !images.length && !actions.length) return null;

            return (
              <div key={msg.id} className="flex flex-col items-start space-y-1">
                <div className="flex items-center gap-1.5 ml-1">
                  <AgentAvatar
                    avatar={msg.senderAvatar || agents.find((a) => a.id === msg.senderId)?.avatar || selectedChat.avatar}
                    className="w-5 h-5 text-[11px] bg-slate-100 border border-slate-200"
                  />
                  <span className="text-[11px] font-semibold text-slate-700">
                    {msg.senderName || selectedChat.name}
                  </span>
                  <span className="text-[10px] text-slate-400">
                    {msg.timestamp}
                  </span>
                </div>

                <div className={`border rounded-2xl rounded-tl-xs px-4 py-2.5 text-xs shadow-xs max-w-full md:max-w-xl leading-relaxed break-words ${
                  msg.failed ? "bg-red-50 border-red-200 text-red-800" : "bg-white border-slate-200/80 text-slate-800"
                }`}>
                  {cleanContent && (msg.failed ? <p className="whitespace-pre-wrap">{cleanContent}</p> : <Markdown text={cleanContent} />)}

                  {msg.failed && (
                    <button type="button" disabled={isTyping} onClick={() => handleSendMessage(msg.failed!.retry)} className="mt-2 font-semibold underline disabled:opacity-50">
                      Try again
                    </button>
                  )}

                  {actions.map((a: any) => (
                    <ActionCard key={a.action_id} actionId={a.action_id} tool={a.tool} args={a.args} />
                  ))}

                  {images.map(({ url: imageUrl, title: imageTitle }) => (
                    <div key={imageUrl} className="mt-2.5 rounded-xl overflow-hidden border border-slate-200 shadow-sm max-w-md bg-slate-900 group relative">
                      <img
                        src={imageUrl}
                        alt={imageTitle}
                        className="w-full h-auto object-cover max-h-80 rounded-xl transition group-hover:scale-[1.01]"
                        loading="lazy"
                      />
                      <div className="p-2 bg-white flex items-center justify-between border-t border-slate-100">
                        <span className="text-[11px] font-medium text-slate-700 truncate max-w-[240px] flex items-center gap-1.5">
                          <ImageIcon className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" />
                          <span>{imageTitle}</span>
                        </span>
                        <a
                          href={imageUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[11px] font-semibold text-[#00a884] hover:underline flex items-center gap-1"
                        >
                          <span>Fullsize</span>
                          <span>↗</span>
                        </a>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}

          {loadError && (
            <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-xl px-4 py-3 w-max max-w-xl">
              {loadError} <button type="button" onClick={() => window.location.reload()} className="font-semibold underline ml-1">Reload</button>
            </div>
          )}

          {/* Active Tool Status Indicator */}
          {activeToolStatus && (
            <div className="flex items-center gap-2 text-xs text-emerald-800 bg-emerald-50 px-3.5 py-1.5 rounded-full w-max shadow-xs border border-emerald-200 animate-pulse">
              <span className="w-2 h-2 rounded-full bg-[#00D35A] animate-ping"></span>
              {activeToolStatus.tool === "web_search" ? (
                <Search className="w-3.5 h-3.5 text-emerald-700 flex-shrink-0" />
              ) : activeToolStatus.tool === "image_generate" ? (
                <ImageIcon className="w-3.5 h-3.5 text-emerald-700 flex-shrink-0" />
              ) : activeToolStatus.tool === "read_url" || activeToolStatus.tool === "scrape_url" ? (
                <Globe className="w-3.5 h-3.5 text-emerald-700 flex-shrink-0" />
              ) : (
                <Cpu className="w-3.5 h-3.5 text-emerald-700 flex-shrink-0" />
              )}
              <span className="font-medium">{activeToolStatus.label}</span>
            </div>
          )}

          {/* Typing Indicator */}
          {isTyping && !activeToolStatus && (
            <div className="flex items-center gap-2 text-xs text-slate-500 bg-white/95 px-3.5 py-1.5 rounded-full w-max shadow-xs border border-slate-200 animate-pulse">
              <span className="w-2 h-2 rounded-full bg-[#00D35A] animate-ping"></span>
              <span>Thinking...</span>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* 4. Chat Input Bar (Red Box 2 + Red Box 3) */}
        <div className="px-3 pb-3 md:px-6 md:pb-6 pt-1 z-20">
          <div className="bg-white rounded-2xl border border-slate-200/90 shadow-sm p-3.5 flex flex-col justify-between min-h-[110px] relative">
            {/* Middle: Text Input Area */}
            <div className="flex-1 relative">
              <textarea
                ref={textareaRef}
                rows={2}
                placeholder={isRecordingVoice ? "Listening. Speak now." : "Write a message"}
                value={messageInput}
                onChange={(e) => setMessageInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSendMessage();
                  }
                }}
                className={`w-full bg-transparent outline-none text-xs text-slate-800 placeholder-slate-400 resize-none font-sans ${isRecordingVoice ? "text-emerald-700 font-semibold" : ""}`}
              />

              {/* Pulsing Voice Indicator */}
              {isRecordingVoice && (
                <div className="absolute right-2 top-2 flex items-center gap-1.5 text-xs text-red-500 font-semibold animate-pulse">
                  <span className="w-2.5 h-2.5 rounded-full bg-red-500 animate-ping"></span>
                  <span>Listening {recordingSeconds}s</span>
                </div>
              )}
            </div>

            {/* Bottom Controls Row */}
            <div className="flex items-center justify-between pt-1">
              {/* Red Box 2: Left Action Buttons (+, Wrench, Plug) */}
              <div className="flex items-center gap-2 text-slate-400">
                {/* Plus Button */}
                <button
                  type="button"
                  onClick={() => setShowActionHub(true)}
                  className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 text-lg font-light leading-none transition"
                  title="Action Hub / New Agent Task"
                >
                  +
                </button>

                {/* Wrench Button */}
                <button
                  type="button"
                  onClick={() => setShowSkillLibrary(true)}
                  className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                  title="Tools & Skills Library"
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
                  </svg>
                </button>

                {/* Plug Button (Electrical Plug icon matching screenshot) */}
                <button
                  type="button"
                  onClick={() => setShowConnectors(true)}
                  className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                  title="Connectors & MCP Integrations"
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M9 3v4m6-4v4M8 7h8a2 2 0 012 2v3a5 5 0 01-5 5h-2a5 5 0 01-5-5V9a2 2 0 012-2zm4 10v4" />
                  </svg>
                </button>
              </div>

              {/* Red Box 3: Right Controls Group */}
              <div className="flex items-center gap-1.5 sm:gap-2.5 text-slate-400 text-sm">
                {/* Model picker */}
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setShowModeDropdown(!showModeDropdown)}
                    className="flex items-center gap-1.5 text-[11px] font-medium text-slate-700 hover:text-slate-900 transition px-2 py-1 rounded-md hover:bg-slate-100 border border-slate-200/70 max-w-[110px] sm:max-w-[180px]"
                  >
                    <ModelLogo provider={models.find((m) => m.id === modelId)?.provider} />
                    <span className="truncate">{models.find((m) => m.id === modelId)?.name ?? "Auto"}</span>
                    <span className="text-[9px] text-slate-400">⌵</span>
                  </button>
                  {showModeDropdown && (
                    <div className="absolute bottom-full right-0 mb-2 w-72 bg-white border border-slate-200 rounded-xl shadow-xl py-1 z-40 text-xs">
                      {[{ id: "auto", name: "Auto", provider: "", ready: true }, ...models].map((m) => (
                        <button
                          key={m.id}
                          type="button"
                          disabled={!m.ready}
                          onClick={() => {
                            setModelId(m.id);
                            setShowModeDropdown(false);
                          }}
                          className={`w-full text-left px-3 py-2 flex items-center justify-between gap-2 disabled:opacity-60 ${
                            m.id === modelId ? "bg-emerald-50/70 font-semibold text-slate-900" : "text-slate-700 enabled:hover:bg-slate-50"
                          }`}
                        >
                          <span className="flex items-center gap-2 min-w-0">
                            <ModelLogo provider={m.provider} />
                            <span className="min-w-0">
                              <span className="block truncate">{m.name}</span>
                              {!m.ready && <span className="block text-[10px] text-slate-500">{m.provider === "ollama" ? "Not set up on this server" : "Add your key in Settings"}</span>}
                              {m.id === "auto" && <span className="block text-[10px] text-slate-500 font-normal">The best model this server has</span>}
                            </span>
                          </span>
                          {m.id === modelId && <Check className="w-3.5 h-3.5 text-[#00D35A] flex-shrink-0" />}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {/* Sparkle / Agent reasoning icon */}
                <button
                  type="button"
                  onClick={improvePrompt}
                  className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                  title="Improve my message"
                >
                  <Sparkles className="w-4 h-4 text-slate-500 hover:text-emerald-600 transition" />
                </button>

                {/* Chat Templates / Prompt library */}
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setShowPromptTemplates(!showPromptTemplates)}
                    className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                    title="Prompt Templates"
                  >
                    <FileText className="w-4 h-4 text-slate-500 hover:text-emerald-600 transition" />
                  </button>

                  {showPromptTemplates && (
                    <div className="absolute bottom-full right-0 mb-2 w-72 bg-white border border-slate-200 rounded-2xl shadow-xl p-2 z-40 text-xs animate-in fade-in">
                      <div className="px-2.5 py-1.5 font-bold text-slate-800 border-b border-slate-100 mb-1 flex items-center justify-between">
                        <span>Select Prompt Template</span>
                        
                      </div>
                      {[
                        ["Explain a topic simply", "Explain this in simple words, with one everyday example: "],
                        ["Write a short video script", "Write a 30-second video script with a strong first line, about: "],
                        ["Summarize a web page", "Read this page and give me the 5 main points: https://"],
                        ["Reply to a customer", "Write a polite, short reply to this customer message:\n\n"],
                      ].map(([label, prompt]) => (
                        <button
                          key={label}
                          type="button"
                          onClick={() => {
                            setMessageInput(prompt);
                            setShowPromptTemplates(false);
                            textareaRef.current?.focus();
                          }}
                          className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-emerald-50 text-slate-700 transition flex items-center gap-2"
                        >
                          <FileText className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" />
                          <span className="font-medium text-xs">{label}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {/* Scissors */}
                <button
                  type="button"
                  onClick={() => {
                    setMessageInput("");
                    showToast("Prompt cleared ✂️");
                  }}
                  className="w-7 h-7 hidden sm:flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                  title="Clear Prompt"
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <circle cx="6" cy="6" r="3" strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} />
                    <circle cx="6" cy="18" r="3" strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} />
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M20 4L8.12 15.88M14.47 14.48L20 20M8.12 8.12L12 12" />
                  </svg>
                </button>

                {/* Font 'A' (Text Formatting) */}
                <button
                  type="button"
                  onClick={() => {
                    setMessageInput((prev) => (prev ? `**${prev}**` : "```python\n# Code snippet here\n```"));
                    showToast("Markdown format inserted");
                  }}
                  className="w-7 h-7 hidden sm:flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 font-serif font-bold text-xs transition"
                  title="Insert Formatting"
                >
                  A
                </button>

                {/* Emoji Face */}
                <div className="relative hidden sm:block">
                  <button
                    type="button"
                    onClick={() => setShowEmojiPicker(!showEmojiPicker)}
                    className="w-7 h-7 flex items-center justify-center rounded-lg hover:bg-slate-100 hover:text-slate-700 transition"
                    title="Insert Emoji"
                  >
                    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <circle cx="12" cy="12" r="10" strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} />
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.8} d="M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01" />
                    </svg>
                  </button>

                  {/* Emoji Palette */}
                  {showEmojiPicker && (
                    <div className="absolute bottom-full right-0 mb-2 w-52 bg-white border border-slate-200 rounded-2xl shadow-xl p-2.5 z-40 animate-in fade-in grid grid-cols-5 gap-2 text-base">
                      {["😊", "👍", "🔥", "🚀", "💡", "❤️", "🤖", "✨", "📄", "⚡", "🎬", "💻", "🎉", "👏", "🎯"].map((emoji) => (
                        <button
                          key={emoji}
                          type="button"
                          onClick={() => {
                            setMessageInput((prev) => prev + " " + emoji);
                            setShowEmojiPicker(false);
                          }}
                          className="hover:scale-125 transition text-center p-1 rounded hover:bg-slate-100"
                        >
                          {emoji}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {/* Green Circular Microphone / Send Button */}
                <button
                  type="button"
                  onClick={() => {
                    if (isTyping) {
                      abortRef.current?.abort();
                    } else if (messageInput.trim()) {
                      handleSendMessage();
                    } else {
                      handleToggleVoice();
                    }
                  }}
                  className={`w-9 h-9 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white flex items-center justify-center shadow-sm active:scale-95 transition flex-shrink-0 ${
                    isRecordingVoice ? "ring-4 ring-[#00D35A]/30 animate-pulse bg-red-500 hover:bg-red-600" : ""
                  }`}
                  title={isTyping ? "Stop" : messageInput.trim() ? "Send message" : isRecordingVoice ? "Stop listening" : "Voice typing"}
                >
                  {isTyping ? (
                    <span className="w-3 h-3 rounded-sm bg-white" />
                  ) : messageInput.trim() ? (
                    <svg className="w-4 h-4 fill-current ml-0.5" viewBox="0 0 24 24">
                      <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
                    </svg>
                  ) : (
                    <svg className="w-4 h-4 fill-none stroke-current" strokeWidth={2.2} viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
                    </svg>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>



      {/* Modals and drawers */}
      <ChatHeaderFlyout
        isOpen={showChatOptions}
        onClose={() => setShowChatOptions(false)}
        onCreateGroup={() => {
          setShowChatOptions(false);
          setShowGroupCreation(true);
        }}
        onDelete={async () => {
          try {
            await api.deleteConversation(selectedChat.id);
            const left = chatItems.filter((c) => c.id !== selectedChat.id);
            setChatItems(left);
            setSelectedChatId(left[0]?.id || "");
          } catch (e: any) {
            showToast(e.message);
          }
        }}
        members={members}
        agentName={selectedChat.name}
        agentAvatar={selectedChat.avatar}
      />

      <ActionHubModal
        isOpen={showActionHub}
        onClose={() => setShowActionHub(false)}
        onActionSelect={handleActionSelect}
      />
      <SkillLibraryModal
        isOpen={showSkillLibrary}
        onClose={() => setShowSkillLibrary(false)}
        onTry={(text) => {
          setMessageInput(text);
          setShowSkillLibrary(false);
          textareaRef.current?.focus();
        }}
        onConnect={() => {
          setShowSkillLibrary(false);
          setShowConnectors(true);
        }}
      />
      <ConnectorsModal isOpen={showConnectors} onClose={() => setShowConnectors(false)} />
      <GroupCreationModal
        isOpen={showGroupCreation}
        onClose={() => setShowGroupCreation(false)}
        onGroupCreated={(newConv) => {
          const newChat = toChatItem(newConv);
          setChatItems((prev) => [newChat, ...prev]);
          setSelectedChatId(newConv.id);
          setPhoneView("chat");
          showToast(`Group "${newChat.name}" is ready.`);
        }}
      />
      <SearchMediaDrawer isOpen={showSearchDrawer} onClose={() => setShowSearchDrawer(false)} messages={currentMessages} />

      {/* Hidden file input */}
      <input
        type="file"
        ref={fileInputRef}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) handleFile(file);
          e.target.value = "";
        }}
        className="hidden"
      />
    </div>
  );
}

export default function ChatPage() {
  return (
    <Suspense fallback={<div className="flex h-screen items-center justify-center bg-slate-50 text-slate-400">Loading Chat...</div>}>
      <ChatPageContent />
    </Suspense>
  );
}
