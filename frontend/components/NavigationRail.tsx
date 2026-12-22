"use client";
import React, { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { clearSession } from "@/lib/session";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

export default function NavigationRail() {
  const pathname = usePathname();
  const router = useRouter();
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [me, setMe] = useState<{ email: string; full_name?: string | null } | null>(null);

  useEffect(() => {
    if (typeof window === "undefined" || !localStorage.getItem("token")) return;
    api.me().then(setMe).catch(() => setMe(null));
  }, []);

  const displayName = me?.full_name || me?.email?.split("@")[0] || "Guest";
  const initials = displayName
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <>
      <aside className="w-16 h-screen bg-white border-r border-slate-200/90 flex flex-col items-center py-3 select-none z-30 flex-shrink-0">
        {/* 1. Brand Logo (Abrazy Green Circle with stylized 'A' monogram) */}
        <Link className="mb-4" href="/chat" title="Abrazy AI">
          <div className="w-10 h-10 rounded-full bg-[#00D35A] hover:bg-[#00be51] flex items-center justify-center text-white font-extrabold shadow-sm transition-transform active:scale-95">
            {/* Abrazy stylized 'A' mark */}
            <span className="text-xl font-black tracking-tighter text-white select-none">
              A
            </span>
          </div>
        </Link>

        {/* 2. Primary Navigation Group */}
        <div className="flex flex-col items-center gap-2.5 w-full">
          {/* Chats (Active with soft green background in screenshot) */}
          <Link
            href="/chat"
            title="Chats"
            className={`w-10 h-10 flex items-center justify-center rounded-xl transition ${
              pathname === "/chat"
                ? "bg-[#eaf8ee] text-[#00D35A]"
                : "text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            }`}
          >
            <svg className="w-6 h-6" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
            </svg>
          </Link>

          {/* Agents / Bot */}
          <Link
            href="/discover"
            title="Agents"
            className={`w-10 h-10 flex items-center justify-center rounded-xl transition ${
              pathname.startsWith("/discover")
                ? "bg-[#eaf8ee] text-[#00D35A]"
                : "text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            }`}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
              <rect x="4" y="6" width="16" height="13" rx="3" />
              <circle cx="9" cy="12" r="1.5" fill="currentColor" />
              <circle cx="15" cy="12" r="1.5" fill="currentColor" />
              <path strokeLinecap="round" d="M12 2v4M2 13h2M20 13h2" />
            </svg>
          </Link>

          {/* Automations */}
          <Link
            href="/automations"
            title="Automations"
            className={`w-10 h-10 flex items-center justify-center rounded-xl transition ${
              pathname.startsWith("/automations")
                ? "bg-[#eaf8ee] text-[#00D35A]"
                : "text-slate-400 hover:text-slate-700 hover:bg-slate-100"
            }`}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M10.5 6h9.75M10.5 6a1.5 1.5 0 11-3 0m3 0a1.5 1.5 0 10-3 0M3.75 6H7.5m3 12h9.75m-9.75 0a1.5 1.5 0 01-3 0m3 0a1.5 1.5 0 00-3 0m-3.75 0H7.5m9-6h3.75m-3.75 0a1.5 1.5 0 01-3 0m3 0a1.5 1.5 0 00-3 0m-9.75 0h9.75" />
            </svg>
          </Link>

          {/* Brain / Skills with green '57' badge */}
          <Link
            href="/memory"
            title="Memory"
            className={`w-10 h-10 flex items-center justify-center rounded-xl transition ${pathname.startsWith("/memory") ? "bg-[#eaf8ee] text-[#00D35A]" : "text-slate-400 hover:text-slate-700 hover:bg-slate-100"}`}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 1 1 7.072 0l-.548.547A3.374 3.374 0 0 0 14 18.469V19a2 2 0 1 1-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
            </svg>
          </Link>

          {/* Layers / Workspace */}
          <Link
            href="/feed"
            title="Feed"
            className={`w-10 h-10 flex items-center justify-center rounded-xl transition ${pathname.startsWith("/feed") ? "bg-[#eaf8ee] text-[#00D35A]" : "text-slate-400 hover:text-slate-700 hover:bg-slate-100"}`}
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5" />
            </svg>
          </Link>
        </div>

        {/* Spacer */}
        <div className="flex-1" />

        {/* 3. Bottom Utilities Group */}
        <div className="flex flex-col items-center gap-2.5 w-full">
          {/* User Profile Avatar Popover */}
          <div className="relative mt-1">
            <button
              type="button"
              onClick={() => setShowUserMenu(!showUserMenu)}
              className="relative w-8 h-8 rounded-full overflow-hidden ring-1 ring-slate-200 hover:ring-[#00D35A] transition"
            >
              <div className="w-full h-full bg-slate-800 flex items-center justify-center text-white text-[10px] font-bold">
                {initials}
              </div>
            </button>

            {showUserMenu && (
              <div className="absolute bottom-2 left-14 w-60 bg-white border border-slate-200 rounded-2xl shadow-xl p-2 z-50 text-xs animate-in fade-in zoom-in-95 duration-150">
                <div className="p-3 border-b border-slate-100">
                  <p className="font-bold text-slate-900 text-sm">{displayName}</p>
                  <p className="text-slate-500">{me?.email || "Not signed in"}</p>
                </div>
                <button
                  onClick={() => router.push("/settings")}
                  className="w-full text-left px-3 py-2 text-slate-700 hover:bg-slate-50 rounded-xl transition mt-1"
                >
                  Settings & Account
                </button>
                <button
                  onClick={() => {
                    clearSession();
                    router.push("/auth/login");
                  }}
                  className="w-full text-left px-3 py-2 text-red-600 hover:bg-red-50 rounded-xl transition"
                >
                  Sign Out
                </button>
              </div>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}

