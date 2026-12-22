"use client";
import { useState } from "react";

interface SearchMediaDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  /** Messages of the open chat */
  messages: { id: string; content: string; senderName?: string; role: string; timestamp: string; artifacts?: any[] }[];
}

/** Search the open chat's messages and see the images made in it. */
export default function SearchMediaDrawer({ isOpen, onClose, messages }: SearchMediaDrawerProps) {
  const [tab, setTab] = useState<"messages" | "images">("messages");
  const [query, setQuery] = useState("");
  if (!isOpen) return null;

  const q = query.trim().toLowerCase();
  const found = messages.filter((m) => m.content && m.content.toLowerCase().includes(q));
  const images = messages
    .flatMap((m) => (m.artifacts ?? []).filter((a) => a?.type === "image"))
    .filter((a) => (a.title ?? "").toLowerCase().includes(q));

  return (
    <>
      <div className="fixed inset-0 bg-black/30 z-40" onClick={onClose} />
      <div className="fixed top-0 right-0 h-full w-full md:w-[480px] bg-white shadow-2xl z-50 flex flex-col">
        <div className="border-b border-gray-200 p-4">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-xl font-bold text-gray-900">Search this chat</h2>
            <button onClick={onClose} aria-label="Close" className="w-8 h-8 flex items-center justify-center hover:bg-gray-100 rounded-full text-gray-600">✕</button>
          </div>
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search messages and images"
            className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-green-500 mb-3"
          />
          <div className="flex gap-2">
            {([["messages", `Messages (${found.length})`], ["images", `Images (${images.length})`]] as const).map(([id, label]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`px-4 py-2 rounded-lg text-sm font-medium ${tab === id ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-4">
          {tab === "messages" ? (
            <div className="space-y-3">
              {found.map((m) => (
                <div key={m.id} className="p-3 bg-gray-50 rounded-lg">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-sm font-semibold text-gray-900">{m.role === "user" ? "You" : m.senderName}</span>
                    <span className="text-xs text-gray-500">{m.timestamp}</span>
                  </div>
                  <p className="text-sm text-gray-700 whitespace-pre-wrap line-clamp-6">{m.content}</p>
                </div>
              ))}
              {found.length === 0 && <p className="text-sm text-gray-500 text-center py-10">No messages found.</p>}
            </div>
          ) : (
            <div className="grid grid-cols-3 gap-2">
              {images.map((a, i) => (
                <a key={i} href={a.url} target="_blank" rel="noopener noreferrer" title={a.title} className="aspect-square bg-gray-100 rounded-lg overflow-hidden">
                  <img src={a.url} alt={a.title ?? ""} loading="lazy" className="w-full h-full object-cover" />
                </a>
              ))}
              {images.length === 0 && <p className="col-span-3 text-sm text-gray-500 text-center py-10">No images in this chat yet.</p>}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
