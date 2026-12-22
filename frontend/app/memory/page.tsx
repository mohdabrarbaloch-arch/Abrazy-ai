"use client";

import { useEffect, useRef, useState, useCallback, useMemo } from "react";
import dynamic from "next/dynamic";
import { Search } from "lucide-react";
import NavigationRail from "@/components/NavigationRail";
import { api, authFetch, errorText } from "@/lib/api";

// Dynamic import with SSR disabled for force graph
const ForceGraph2D = dynamic(() => import("react-force-graph-2d"), {
  ssr: false,
});

interface MemoryNode {
  id: string;
  title: string;
  category: string;
  color: string;
  size: number;
  content: string;
  created_at: string;
  updated_at: string;
}

interface MemoryLink {
  id: string;
  source: string;
  target: string;
  strength: number;
  label?: string;
}

interface GraphData {
  nodes: MemoryNode[];
  links: MemoryLink[];
  stats: {
    total_nodes: number;
    total_links: number;
    unlinked: number;
  };
}

const EMPTY: GraphData = { nodes: [], links: [], stats: { total_nodes: 0, total_links: 0, unlinked: 0 } };

export default function MemoryPage() {
  const [graphData, setGraphData] = useState<GraphData>(EMPTY);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [onlyConnected, setOnlyConnected] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [note, setNote] = useState({ title: "", content: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await authFetch("/api/memory/graph");
      if (!res.ok) throw new Error(await errorText(res));
      setGraphData(await res.json());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const open = graphData.nodes.find((n) => n.id === selected);

  // Get all unique categories
  const categories = useMemo(() => {
    const cats = Array.from(new Set(graphData.nodes.map((n) => n.category)));
    return ["All", ...cats.sort()];
  }, [graphData.nodes]);

  // Filter nodes based on search, category, and connection status
  const filteredData = useMemo(() => {
    let nodes = graphData.nodes;

    // Search filter
    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      nodes = nodes.filter(
        (n) =>
          n.title.toLowerCase().includes(query) ||
          n.category.toLowerCase().includes(query) ||
          n.content.toLowerCase().includes(query)
      );
    }

    // Category filter
    if (selectedCategory !== "All") {
      nodes = nodes.filter((n) => n.category === selectedCategory);
    }

    // Connected nodes filter
    if (onlyConnected) {
      const connectedNodeIds = new Set<string>();
      graphData.links.forEach((link) => {
        connectedNodeIds.add(link.source);
        connectedNodeIds.add(link.target);
      });
      nodes = nodes.filter((n) => connectedNodeIds.has(n.id));
    }

    const nodeIds = new Set(nodes.map((n) => n.id));
    const links = graphData.links.filter(
      (l) => nodeIds.has(l.source) && nodeIds.has(l.target)
    );

    return { nodes, links };
  }, [graphData, searchQuery, selectedCategory, onlyConnected]);

  // The graph library changes the objects it is given, so it gets copies
  const drawn = useMemo(
    () => ({ nodes: filteredData.nodes.map((n) => ({ ...n })), links: filteredData.links.map((l) => ({ ...l })) }),
    [filteredData]
  );

  // Node canvas rendering
  const nodeCanvasObject = useCallback((node: any, ctx: CanvasRenderingContext2D, scale: number) => {
    const r = (node.size || 12) / 2;
    ctx.beginPath();
    ctx.arc(node.x, node.y, r, 0, 2 * Math.PI);
    ctx.fillStyle = node.color || "#3B82F6";
    ctx.fill();
    // Same text size on screen at every zoom level
    const label = node.title.length > 28 ? `${node.title.slice(0, 27)}...` : node.title;
    ctx.font = `${11 / scale}px Inter, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = "#1F2937";
    ctx.fillText(label, node.x, node.y + r + 3 / scale);
  }, []);

  // The graph needs its size in pixels
  const box = useRef<HTMLDivElement>(null);
  const [[width, height], setSize] = useState([600, 560]);
  useEffect(() => {
    if (!box.current) return;
    const seen = new ResizeObserver(([e]) => setSize([e.contentRect.width, e.contentRect.height]));
    seen.observe(box.current);
    return () => seen.disconnect();
  }, []);

  const addNote = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.addMemory({ title: note.title.trim(), content: note.content.trim() });
      setNote({ title: "", content: "" });
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const forget = async (id: string) => {
    setBusy(true);
    setError("");
    try {
      await api.deleteMemory(id);
      setSelected(null);
      await load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const empty = !isLoading && graphData.nodes.length === 0;
  return (
    <div className="flex h-screen bg-[#F8FAFC] overflow-hidden text-slate-800">
      <NavigationRail />
      <div className="flex-1 overflow-y-auto">
        <header className="bg-white border-b border-slate-200 px-6 py-4">
          <h1 className="text-2xl font-extrabold text-slate-900 tracking-tight">Memory</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            What your agents remember about your work. They use a note only when your question is about it.
            {graphData.nodes.length > 0 && ` Notes: ${graphData.stats.total_nodes}. Connections: ${graphData.stats.total_links}.`}
          </p>
        </header>

        <div className="p-4 sm:p-6 grid grid-cols-1 lg:grid-cols-3 gap-6 max-w-7xl mx-auto">
          <div className="lg:col-span-2 min-w-0">
            {graphData.nodes.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 mb-3">
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                  <input
                    type="text"
                    placeholder="Search notes"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="pl-9 pr-4 py-2 bg-white border border-slate-200 rounded-full text-xs outline-none focus:border-[#00D35A]"
                  />
                </div>
                {categories.map((cat) => (
                  <button
                    key={cat}
                    onClick={() => setSelectedCategory(cat)}
                    className={`px-3 py-1.5 rounded-full text-xs font-medium ${selectedCategory === cat ? "bg-[#00D35A] text-white" : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50"}`}
                  >
                    {cat}
                  </button>
                ))}
                <label className="flex items-center gap-1.5 text-xs text-slate-600 ml-1">
                  <input type="checkbox" checked={onlyConnected} onChange={(e) => setOnlyConnected(e.target.checked)} className="accent-[#00D35A]" />
                  Only connected
                </label>
              </div>
            )}
            <div ref={box} className="bg-white rounded-3xl border border-slate-200 overflow-hidden h-[420px] sm:h-[560px] flex items-center justify-center">
              {isLoading ? (
                <p className="text-sm text-slate-500">Loading your notes...</p>
              ) : empty ? (
                <div className="text-center p-8 max-w-sm">
                  <h2 className="font-bold text-slate-900">Nothing remembered yet</h2>
                  <p className="text-sm text-slate-500 mt-1.5">Chat with an agent and the main points appear here, or write the first note yourself.</p>
                </div>
              ) : (
                <ForceGraph2D
                  graphData={drawn}
                  width={width}
                  height={height}
                  nodeCanvasObject={nodeCanvasObject}
                  nodeLabel={(node: any) => node.title}
                  linkColor={() => "#CBD5E1"}
                  linkWidth={(link: any) => link.strength || 1}
                  backgroundColor="#ffffff"
                  cooldownTicks={100}
                  minZoom={0.5}
                  maxZoom={4}
                  onNodeClick={(node: any) => setSelected(node.id)}
                />
              )}
            </div>
          </div>

          <div className="space-y-4">
            {error && <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-2xl px-4 py-3">{error}</p>}
            {open && (
              <div className="bg-white rounded-3xl border border-slate-200 p-5">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="font-bold text-sm text-slate-900">{open.title}</h2>
                  <button type="button" onClick={() => setSelected(null)} aria-label="Close" className="text-slate-400 hover:text-slate-700">✕</button>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">{open.category}, {new Date(open.updated_at).toLocaleDateString()}</p>
                <p className="text-xs text-slate-700 mt-3 whitespace-pre-wrap break-words max-h-60 overflow-y-auto">{open.content || "No details."}</p>
                <button type="button" disabled={busy} onClick={() => forget(open.id)} className="mt-4 text-xs font-semibold text-red-600 hover:underline disabled:opacity-50">
                  Forget this note
                </button>
              </div>
            )}
            <form onSubmit={addNote} className="bg-white rounded-3xl border border-slate-200 p-5 space-y-3">
              <h2 className="font-bold text-sm text-slate-900">Add a note</h2>
              <input
                required
                maxLength={255}
                value={note.title}
                onChange={(e) => setNote({ ...note, title: e.target.value })}
                placeholder="Title, e.g. Shop opening hours"
                className="w-full px-3 py-2 border border-slate-200 rounded-xl text-xs outline-none focus:border-[#00D35A]"
              />
              <textarea
                rows={3}
                maxLength={4000}
                value={note.content}
                onChange={(e) => setNote({ ...note, content: e.target.value })}
                placeholder="What should agents know?"
                className="w-full px-3 py-2 border border-slate-200 rounded-xl text-xs outline-none focus:border-[#00D35A] resize-none"
              />
              <button disabled={busy || !note.title.trim()} className="px-5 py-2 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white text-xs font-semibold disabled:opacity-50">
                Save note
              </button>
            </form>
            {graphData.nodes.length > 0 && (
              <div className="bg-white rounded-3xl border border-slate-200 p-3">
                <h2 className="font-bold text-sm text-slate-900 px-2 pt-2 pb-1">Newest</h2>
                {graphData.nodes.slice(0, 10).map((n) => (
                  <button key={n.id} type="button" onClick={() => setSelected(n.id)} className="w-full text-left px-2 py-2 rounded-xl hover:bg-slate-50">
                    <span className="block text-xs font-medium text-slate-800 truncate">{n.title}</span>
                    <span className="block text-[11px] text-slate-500">{n.category}, {new Date(n.updated_at).toLocaleDateString()}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
