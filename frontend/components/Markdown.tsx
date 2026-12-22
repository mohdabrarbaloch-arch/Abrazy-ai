"use client";
import { useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

function CodeBlock({ children }: { children: React.ReactNode }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative my-2">
      <button
        type="button"
        onClick={async (e) => {
          const text = e.currentTarget.parentElement?.querySelector("pre")?.innerText ?? "";
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
        }}
        className="absolute right-2 top-2 rounded-md bg-slate-700 px-2 py-0.5 text-[10px] text-slate-100 hover:bg-slate-600"
      >
        {copied ? "Copied" : "Copy"}
      </button>
      <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 pr-16 text-[11px] leading-relaxed text-slate-100">{children}</pre>
    </div>
  );
}

const parts: Components = {
  p: ({ children }) => <p className="my-1.5 first:mt-0 last:mb-0">{children}</p>,
  h1: ({ children }) => <h3 className="mt-3 mb-1 text-sm font-bold">{children}</h3>,
  h2: ({ children }) => <h3 className="mt-3 mb-1 text-sm font-bold">{children}</h3>,
  h3: ({ children }) => <h4 className="mt-2 mb-1 font-bold">{children}</h4>,
  ul: ({ children }) => <ul className="my-1.5 list-disc space-y-0.5 pl-5">{children}</ul>,
  ol: ({ children, start }) => <ol start={start} className="my-1.5 list-decimal space-y-0.5 pl-5">{children}</ol>,
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer" className="break-all font-medium text-[#008f6f] underline">{children}</a>
  ),
  // Never load a picture just because the text names one: a hostile web page could make the agent
  // write an image link that carries the chat to someone else's server. Real images are artifacts.
  img: ({ src, alt }) => (
    <a href={typeof src === "string" ? src : undefined} target="_blank" rel="noopener noreferrer" className="text-[#008f6f] underline">{alt || "image"}</a>
  ),
  blockquote: ({ children }) => <blockquote className="my-2 border-l-2 border-slate-300 pl-3 text-slate-600">{children}</blockquote>,
  table: ({ children }) => <div className="my-2 overflow-x-auto"><table className="border-collapse text-left">{children}</table></div>,
  th: ({ children }) => <th className="border border-slate-200 bg-slate-50 px-2 py-1 font-semibold">{children}</th>,
  td: ({ children }) => <td className="border border-slate-200 px-2 py-1 align-top">{children}</td>,
  hr: () => <hr className="my-3 border-slate-200" />,
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  code: ({ className, children }) =>
    className || String(children).includes("\n") ? <code>{children}</code> : <code className="rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-800">{children}</code>,
};

/** Agent answers: headings, lists, tables, code and links. Raw HTML in the text is never run. */
export default function Markdown({ text }: { text: string }) {
  return <ReactMarkdown remarkPlugins={[remarkGfm]} components={parts}>{text}</ReactMarkdown>;
}
