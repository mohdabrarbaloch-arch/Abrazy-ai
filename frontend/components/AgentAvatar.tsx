"use client";
import { useEffect, useState } from "react";

/** An agent's picture: an emoji, or an image link. Shows 🤖 when the picture cannot load. */
export default function AgentAvatar({ avatar, className = "" }: { avatar?: string | null; className?: string }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [avatar]);
  const picture = avatar?.startsWith("http");
  return (
    <span className={`inline-flex items-center justify-center overflow-hidden rounded-full flex-shrink-0 ${className}`}>
      {picture && !broken ? (
        <img src={avatar!} alt="" loading="lazy" onError={() => setBroken(true)} className="w-full h-full object-cover" />
      ) : (
        <span>{picture ? "🤖" : avatar || "🤖"}</span>
      )}
    </span>
  );
}
