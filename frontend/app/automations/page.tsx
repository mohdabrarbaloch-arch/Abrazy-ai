"use client";
import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { X } from "lucide-react";
import Markdown from "@/components/Markdown";
import NavigationRail from "@/components/NavigationRail";
import { api, token } from "@/lib/api";

interface MyAutomation {
  id: string;
  title: string;
  description: string;
  prompt_template: string;
  schedule_cron: string;
  timezone: string;
  category: string;
  is_active: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: "running" | "success" | "failed" | null;
  last_error: string | null;
  last_result: string | null;
}

interface AutomationTemplate {
  id: string;
  category: "work" | "life";
  title: string;
  description: string;
  iconName: string;
  compiledPrompt: string;
}

const WORK_TEMPLATES: AutomationTemplate[] = [
  {
    id: "work-meeting",
    category: "work",
    title: "Meeting prep",
    description: "Before a meeting, get talking points and questions",
    iconName: "bell",
    compiledPrompt: "Prepare me for this meeting. Topic and people: [write them here]. Give me 5 talking points, 3 questions to ask, and recent news about the topic with links.",
  },
  {
    id: "work-brief",
    category: "work",
    title: "Daily work brief",
    description: "A short morning plan from the goals you write here",
    iconName: "newspaper",
    compiledPrompt: "Every morning, turn my goals into a plan for today: the 3 most important tasks, one risk, and a small first step for each. My goals this month: [write them here]",
  },
  {
    id: "work-competitor",
    category: "work",
    title: "Competitor and industry news",
    description: "Regular summary of what changed, with links",
    iconName: "eye",
    compiledPrompt: "Search the web for news from the last few days about these companies or products: [names]. List only real changes (new products, prices, announcements) with the date and link. If there is nothing new, say so in one line.",
  },
  {
    id: "work-squad",
    category: "work",
    title: "Research a question",
    description: "Findings from several sources, with links",
    iconName: "flask",
    compiledPrompt: "Research this question using several web sources: [question]. Give the answer first, then the evidence with links, then what is still uncertain.",
  },
  {
    id: "work-deck",
    category: "work",
    title: "Outline a deck or report",
    description: "Slide outline with key points and speaker notes",
    iconName: "chart",
    compiledPrompt: "Write a 10-slide outline about [topic] for [audience]. For each slide give a title, 3 short points and speaker notes.",
  },
  {
    id: "work-webpage",
    category: "work",
    title: "Build a small web page",
    description: "Complete HTML you can copy and use",
    iconName: "code",
    compiledPrompt: "Write one complete HTML file for this page: [what it should do]. It must work on phones and need no other files.",
  },
  {
    id: "work-breakdown",
    category: "work",
    title: "Break down a project",
    description: "Sub-tasks with order and time estimates",
    iconName: "tasks",
    compiledPrompt: "Split this project into small tasks: [project]. For each task give the order, an estimate and how I will know it is finished.",
  },
  {
    id: "work-voice",
    category: "work",
    title: "Reply in my voice",
    description: "Draft replies in your own style",
    iconName: "chat",
    compiledPrompt: "Write a reply to this message in my style. My style: [e.g. short, friendly, Roman Urdu]. Message: [paste it here]",
  },
  {
    id: "work-investment",
    category: "work",
    title: "Market research",
    description: "Facts and risks about a market, with sources",
    iconName: "trend",
    compiledPrompt: "Research this market: [market]. Cover size, main players, trends and risks, each with a source link. Facts only: no advice on what to buy or sell.",
  },
  {
    id: "work-goal",
    category: "work",
    title: "Drive a goal",
    description: "A weekly check with the next steps",
    iconName: "target",
    compiledPrompt: "My goal: [goal and deadline]. Progress so far: [write it here]. Each week, tell me the next 3 steps and what could make me late.",
  },
  {
    id: "work-inbox",
    category: "work",
    title: "Sort my messages",
    description: "Paste messages and get what needs a reply",
    iconName: "send",
    compiledPrompt: "Sort these messages into urgent, reply this week and no reply needed, and draft a short reply for the urgent ones. Messages: [paste them here]",
  },
  {
    id: "work-timezone",
    category: "work",
    title: "Handover note",
    description: "A clear update for people in another time zone",
    iconName: "globe",
    compiledPrompt: "Turn my notes into a handover for colleagues in another time zone: decisions, open questions, and who does what next. Notes: [paste them here]",
  },
];

const LIFE_TEMPLATES: AutomationTemplate[] = [
  {
    id: "life-birthday",
    category: "life",
    title: "Birthday and gift ideas",
    description: "Gift ideas before an important date",
    iconName: "cake",
    compiledPrompt: "Suggest 3 gift ideas for [person] who likes [interests]. Budget: [amount]. Add a short birthday message.",
  },
  {
    id: "life-health",
    category: "life",
    title: "Daily habit nudge",
    description: "A short daily message to keep a habit going",
    iconName: "pill",
    compiledPrompt: "Write me one short, friendly message to keep this habit going today: [habit]. Add one easy way to start.",
  },
  {
    id: "life-family",
    category: "life",
    title: "Check in on family",
    description: "A weekly idea for staying in touch",
    iconName: "heart",
    compiledPrompt: "Give me one warm idea and a ready-to-send message to stay in touch with my family this week. About them: [names and interests]",
  },
  {
    id: "life-together",
    category: "life",
    title: "Plan a get-together",
    description: "Places and an invitation message",
    iconName: "coffee",
    compiledPrompt: "Suggest 3 places in [city] for [number] people, with links, and write an invitation message with date and time left blank.",
  },
  {
    id: "life-trip",
    category: "life",
    title: "Plan a trip",
    description: "Day-by-day plan with a rough budget",
    iconName: "plane",
    compiledPrompt: "Plan a [number]-day trip to [place] for [people] with a budget of [amount]. Give a plan for each day, areas to stay in, and a rough cost table. Link your sources.",
  },
  {
    id: "life-media",
    category: "life",
    title: "Make an image or reel script",
    description: "A picture plus a caption",
    iconName: "image",
    compiledPrompt: "Make an image of [idea] in [style], then write a caption and 5 hashtags.",
  },
  {
    id: "life-interest",
    category: "life",
    title: "Daily interest brief",
    description: "Each day, a digest of a topic you care about",
    iconName: "mobile",
    compiledPrompt: "Search the web for the most interesting news of the last day about [topic]. Give 5 items: one sentence each, with the link.",
  },
  {
    id: "life-finance",
    category: "life",
    title: "Think through a purchase",
    description: "Costs, benefits and questions to ask yourself",
    iconName: "wallet",
    compiledPrompt: "Help me think through this purchase: [item and price]. List total cost over a year, cheaper alternatives, and questions I should answer before deciding.",
  },
  {
    id: "life-skill",
    category: "life",
    title: "Learn a skill",
    description: "A weekly plan with practice",
    iconName: "book",
    compiledPrompt: "Make a 4-week plan to learn [skill], with [hours] hours a week. Give daily practice and a small test at the end of each week.",
  },
  {
    id: "life-album",
    category: "life",
    title: "Album captions",
    description: "A story and captions for your photos",
    iconName: "camera",
    compiledPrompt: "I will describe my photos: [descriptions]. Put them in a good order, give each a short caption, and write a 5-sentence story for the album.",
  },
  {
    id: "life-friend",
    category: "life",
    title: "Be there for a friend",
    description: "Kind words for a hard time",
    iconName: "moon",
    compiledPrompt: "My friend is going through a hard time: [what happened]. Write 3 short messages I could send that listen and do not lecture, and suggest one practical way to help.",
  },
  {
    id: "life-deals",
    category: "life",
    title: "Deal watch",
    description: "Looks for offers on something you want",
    iconName: "cart",
    compiledPrompt: "Search the web for current offers on [product] in [country]. List the shop, price and link you found, and the date of each page. Say so if you find no real offer.",
  },
];

function renderTemplateIcon(iconName: string) {
  switch (iconName) {
    case "bell":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M14.857 17.082a23.848 23.848 0 005.454-1.31A8.967 8.967 0 0118 9.75v-.7V9A6 6 0 006 9v.75a8.967 8.967 0 01-2.312 6.022c1.733.64 3.56 1.085 5.455 1.31m5.714 0a24.255 24.255 0 01-5.714 0m5.714 0a3 3 0 11-5.714 0" />
        </svg>
      );
    case "newspaper":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 7.5h1.5m-1.5 3h1.5m-7.5 3h7.5m-7.5 3h7.5m3-9h3.375c.621 0 1.125.504 1.125 1.125V18a2.25 2.25 0 01-2.25 2.25M16.5 7.5V18a2.25 2.25 0 002.25 2.25M16.5 7.5V4.875c0-.621-.504-1.125-1.125-1.125H4.125C3.504 3.75 3 4.254 3 4.875V18a2.25 2.25 0 002.25 2.25h13.5M6 7.5h3v3H6v-3z" />
        </svg>
      );
    case "eye":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M2.036 12.322a1.012 1.012 0 010-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178z" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" />
        </svg>
      );
    case "flask":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9.75 3.104v5.714a2.25 2.25 0 01-.659 1.591L5 14.5m14.25-5.682l-4.091-4.091a2.25 2.25 0 00-1.591-.659V3.104M9.75 3.104a2.25 2.25 0 014.5 0M9.75 3.104h4.5M3 18.75a3 3 0 003 3h12a3 3 0 003-3c0-.98-.473-1.85-1.205-2.4l-3.32-3.32a.75.75 0 00-.53-.22H8.055a.75.75 0 00-.53.22L4.205 16.35C3.473 16.9 3 17.77 3 18.75z" />
        </svg>
      );
    case "chart":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 13.125C3 12.504 3.504 12 4.125 12h2.25c.621 0 1.125.504 1.125 1.125v6.75C7.5 20.496 6.996 21 6.375 21h-2.25A1.125 1.125 0 013 19.875v-6.75zM9.75 8.625c0-.621.504-1.125 1.125-1.125h2.25c.621 0 1.125.504 1.125 1.125v11.25c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V8.625zM16.5 4.125c0-.621.504-1.125 1.125-1.125h2.25C20.496 3 21 3.504 21 4.125v15.75c0 .621-.504 1.125-1.125 1.125h-2.25a1.125 1.125 0 01-1.125-1.125V4.125z" />
        </svg>
      );
    case "code":
    case "globe":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <circle cx="12" cy="12" r="9" />
          <path strokeLinecap="round" d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
        </svg>
      );
    case "tasks":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h3.75M9 15h3.75M9 18h3.75m3 .75H18a2.25 2.25 0 002.25-2.25V6.108c0-1.135-.845-2.098-1.976-2.192a48.424 48.424 0 00-1.123-.08m-5.801 0c-.065.21-.1.433-.1.664 0 .414.336.75.75.75h4.5a.75.75 0 00.75-.75 2.25 2.25 0 00-.1-.664m-5.8 0A2.251 2.251 0 0113.5 2.25H15c1.012 0 1.867.668 2.15 1.586m-5.8 0c-.376.023-.75.05-1.124.08C9.095 4.01 8.25 4.973 8.25 6.108V8.25m0 0H4.875c-.621 0-1.125.504-1.125 1.125v11.25c0 .621.504 1.125 1.125 1.125h9.75c.621 0 1.125-.504 1.125-1.125V9.375c0-.621-.504-1.125-1.125-1.125H8.25zM6.75 12h.008v.008H6.75V12zm0 3h.008v.008H6.75V15zm0 3h.008v.008H6.75V18z" />
        </svg>
      );
    case "chat":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M8.625 12a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H8.25m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H12m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0h-.375M21 12c0 4.556-4.03 8.25-9 8.25a9.764 9.764 0 01-2.555-.337A5.972 5.972 0 015.41 20.97a.75.75 0 01-1.074-.75 5.952 5.952 0 011.085-2.915C4.004 15.86 3 14.03 3 12c0-4.556 4.03-8.25 9-8.25s9 3.694 9 8.25z" />
        </svg>
      );
    case "trend":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 18L9 11.25l4.306 4.307a11.95 11.95 0 015.814-5.519l2.74-1.22m0 0l-5.94-2.28m5.94 2.28l-2.28 5.941" />
        </svg>
      );
    case "target":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <circle cx="12" cy="12" r="9" />
          <circle cx="12" cy="12" r="5" />
          <circle cx="12" cy="12" r="1.5" fill="currentColor" />
        </svg>
      );
    case "send":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.876L5.999 12zm0 0h7.5" />
        </svg>
      );
    case "cake":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 8.25v-1.5m0 1.5c-1.355 0-2.697.056-4.024.166C6.845 8.51 6 9.473 6 10.608v2.513m6-4.871c1.355 0 2.697.056 4.024.166C17.155 8.51 18 9.473 18 10.608v2.513M15 8.25a3 3 0 11-6 0 3 3 0 016 0zm6 6.375a2.25 2.25 0 01-2.25 2.25H5.25A2.25 2.25 0 013 14.625V18a3 3 0 003 3h12a3 3 0 003-3v-3.375z" />
        </svg>
      );
    case "pill":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M19.5 12c0-1.232-.046-2.453-.138-3.662a4.006 4.006 0 00-3.7-3.7 48.678 48.678 0 00-7.324 0 4.006 4.006 0 00-3.7 3.7c-.017.22-.032.441-.046.662M19.5 12l-15 0m15 0c0 1.232-.046 2.453-.138 3.662a4.006 4.006 0 01-3.7 3.7 48.656 48.656 0 01-7.324 0 4.006 4.006 0 01-3.7-3.7c-.017-.22-.032-.441-.046-.662" />
        </svg>
      );
    case "heart":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 8.25c0-2.485-2.099-4.5-4.688-4.5-1.935 0-3.597 1.126-4.312 2.733-.715-1.607-2.377-2.733-4.313-2.733C5.1 3.75 3 5.765 3 8.25c0 7.22 9 12 9 12s9-4.78 9-12z" />
        </svg>
      );
    case "coffee":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M9.75 17L9 20m0 0l-3 1m3-1l3 1M3 6h15a3 3 0 013 3v2a3 3 0 01-3 3H3V6zm15 2h1.5a1.5 1.5 0 011.5 1.5v1a1.5 1.5 0 01-1.5 1.5H18V8z" />
        </svg>
      );
    case "plane":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M6 12L3.269 3.126A59.768 59.768 0 0121.485 12 59.77 59.77 0 013.27 20.876L5.999 12zm0 0h7.5" />
        </svg>
      );
    case "image":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <rect x="3" y="3" width="18" height="18" rx="3" />
          <circle cx="8.5" cy="8.5" r="1.5" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 15l-5-5L5 21" />
        </svg>
      );
    case "mobile":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <rect x="6" y="2" width="12" height="20" rx="3" />
          <path strokeLinecap="round" d="M11 18h2" />
        </svg>
      );
    case "wallet":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21 12a2.25 2.25 0 00-2.25-2.25H15a3 3 0 11-6 0H5.25A2.25 2.25 0 003 12m18 0v6a2.25 2.25 0 01-2.25 2.25H5.25A2.25 2.25 0 013 18v-6m18 0V9M3 12V9m18 0a2.25 2.25 0 00-2.25-2.25H5.25A2.25 2.25 0 003 9m18 0V6a2.25 2.25 0 00-2.25-2.25H5.25A2.25 2.25 0 003 6v3" />
        </svg>
      );
    case "book":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M12 6.042A8.967 8.967 0 006 3.75c-1.052 0-2.062.18-3 .512v14.25A8.987 8.987 0 016 18c2.305 0 4.408.867 6 2.292m0-14.25a8.966 8.966 0 016-2.292c1.052 0 2.062.18 3 .512v14.25A8.987 8.987 0 0018 18a8.967 8.967 0 00-6 2.292m0-14.25v14.25" />
        </svg>
      );
    case "camera":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M6.827 6.175A2.31 2.31 0 015.186 7.23c-.38.054-.757.112-1.134.175C2.999 7.58 2.25 8.507 2.25 9.574V18a2.25 2.25 0 002.25 2.25h15A2.25 2.25 0 0021.75 18V9.574c0-1.067-.75-1.994-1.802-2.169a47.865 47.865 0 00-1.134-.175 2.31 2.31 0 01-1.64-1.055l-.822-1.316a2.192 2.192 0 00-1.736-1.039 48.774 48.774 0 00-5.232 0 2.192 2.192 0 00-1.736 1.039l-.821 1.316z" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M16.5 12.75a4.5 4.5 0 11-9 0 4.5 4.5 0 019 0zM18.75 10.5h.008v.008h-.008V10.5z" />
        </svg>
      );
    case "moon":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M21.752 15.002A9.718 9.718 0 0118 15.75c-5.385 0-9.75-4.365-9.75-9.75 0-1.33.266-2.597.748-3.752A9.753 9.753 0 003 11.25C3 16.635 7.365 21 12.75 21a9.753 9.753 0 009.002-5.998z" />
        </svg>
      );
    case "cart":
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M2.25 3h1.386c.51 0 .955.343 1.087.835l.383 1.437M7.5 14.25a3 3 0 00-3 3h15.75m-12.75-3h11.218c1.121-2.3 2.1-4.684 2.924-7.143a.75.75 0 00-.712-.982H5.106M7.5 14.25L5.106 5.25M7.5 14.25l.383 1.437m0 0a3 3 0 105.734 0m-5.734 0h5.734m0 0a3 3 0 105.734 0" />
        </svg>
      );
    default:
      return (
        <svg className="w-5 h-5 text-emerald-600" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
        </svg>
      );
  }
}

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const DAY_CODES = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
const KINDS = {
  manual: "Only when I press Run",
  daily: "Every day",
  weekdays: "Monday to Friday",
  weekly: "Once a week",
  hours: "Every few hours",
  cron: "Custom (cron)",
} as const;
type Kind = keyof typeof KINDS;

interface Schedule {
  kind: Kind;
  time: string; // HH:MM
  day: number; // 0 = Sunday
  hours: number;
  cron: string;
}
const DEFAULT_SCHEDULE: Schedule = { kind: "daily", time: "09:00", day: 1, hours: 4, cron: "" };

function toCron(s: Schedule): string {
  const [h, m] = s.time.split(":").map(Number);
  if (s.kind === "daily") return `${m} ${h} * * *`;
  if (s.kind === "weekdays") return `${m} ${h} * * mon-fri`;
  if (s.kind === "weekly") return `${m} ${h} * * ${DAY_CODES[s.day]}`;
  if (s.kind === "hours") return `0 */${s.hours} * * *`;
  return s.kind === "cron" ? s.cron.trim() : "";
}

/** Read a saved schedule back into the form. Anything unusual stays a custom one. */
function fromCron(cron: string): Schedule {
  const base = { ...DEFAULT_SCHEDULE, cron };
  if (!cron) return { ...base, kind: "manual" };
  const every = cron.match(/^0 \*\/(\d+) \* \* \*$/);
  if (every) return { ...base, kind: "hours", hours: Number(every[1]) };
  const at = cron.match(/^(\d{1,2}) (\d{1,2}) \* \* (\S+)$/);
  if (!at) return { ...base, kind: "cron" };
  const time = `${at[2].padStart(2, "0")}:${at[1].padStart(2, "0")}`;
  if (at[3] === "*") return { ...base, kind: "daily", time };
  if (at[3] === "mon-fri" || at[3] === "1-5") return { ...base, kind: "weekdays", time };
  const day = DAY_CODES.includes(at[3]) ? DAY_CODES.indexOf(at[3]) : /^[0-7]$/.test(at[3]) ? Number(at[3]) % 7 : -1;
  return day >= 0 ? { ...base, kind: "weekly", time, day } : { ...base, kind: "cron" };
}

function describe(cron: string): string {
  const s = fromCron(cron);
  if (s.kind === "daily") return `Every day at ${s.time}`;
  if (s.kind === "weekdays") return `Monday to Friday at ${s.time}`;
  if (s.kind === "weekly") return `Every ${DAYS[s.day]} at ${s.time}`;
  if (s.kind === "hours") return `Every ${s.hours} hours`;
  return s.kind === "cron" ? `Custom: ${cron}` : "Runs only when you press Run";
}

interface Draft {
  id?: string;
  title: string;
  description: string;
  category: string;
  prompt: string;
  schedule: Schedule;
  timezone: string;
}

const when = (iso: string) => new Date(iso).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const field = "w-full px-3 py-2 border border-slate-200 rounded-xl text-sm outline-none focus:border-[#00D35A] bg-white";

function AutomationsContent() {
  const router = useRouter();
  const params = useSearchParams();
  const [tab, setTab] = useState<"my" | "work" | "life">(params.get("tab") === "my" ? "my" : "work");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<MyAutomation[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [result, setResult] = useState<{ title: string; output: string; conversation_id?: string } | null>(null);

  const say = (text: string) => {
    setToast(text);
    setTimeout(() => setToast(""), 3500);
  };

  const load = useCallback(async () => {
    try {
      setItems(await api.listAutomations());
      setError("");
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    if (!token()) {
      router.replace("/auth/login?next=/automations");
      return;
    }
    load();
  }, [load, router]);

  const act = async (id: string, work: () => Promise<void>) => {
    setBusyId(id);
    setError("");
    try {
      await work();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusyId(null);
      load();
    }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    setSaving(true);
    setError("");
    const body = {
      title: draft.title.trim(),
      description: draft.description,
      prompt_template: draft.prompt.trim(),
      schedule_cron: toCron(draft.schedule),
      timezone: draft.timezone,
    };
    try {
      const saved = draft.id ? await api.updateAutomation(draft.id, body) : await api.createAutomation({ ...body, category: draft.category });
      say(saved.next_run_at && saved.is_active ? `Saved. First run: ${when(saved.next_run_at)}` : "Saved");
      setDraft(null);
      setTab("my");
      load();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const q = query.trim().toLowerCase();
  const templates = (tab === "life" ? LIFE_TEMPLATES : WORK_TEMPLATES).filter((t) => `${t.title} ${t.description}`.toLowerCase().includes(q));
  const mine = (items ?? []).filter((i) => i.title.toLowerCase().includes(q));
  const blanks = draft?.prompt.match(/\[[^\]\n]+\]/g) ?? [];
  const setSchedule = (change: Partial<Schedule>) => setDraft((d) => d && { ...d, schedule: { ...d.schedule, ...change } });

  return (
    <div className="flex h-screen bg-[#F8FAFC] overflow-hidden text-slate-800">
      <NavigationRail />
      <div className="flex-1 flex flex-col h-screen overflow-y-auto">
        <header className="sticky top-0 bg-white/95 backdrop-blur-md z-20 px-4 sm:px-8 py-4 border-b border-slate-200/80 flex flex-wrap items-center gap-4">
          <h1 className="text-2xl font-extrabold text-slate-900 tracking-tight">Automations</h1>
          <div className="flex items-center gap-2">
            {([["my", `Mine${items?.length ? ` (${items.length})` : ""}`], ["work", "Work ideas"], ["life", "Life ideas"]] as const).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setTab(id);
                  setDraft(null);
                  setError("");
                }}
                className={`px-4 py-1.5 rounded-full text-xs font-semibold ${tab === id && !draft ? "bg-[#00D35A] text-white" : "bg-white text-slate-700 border border-slate-200 hover:bg-slate-50"}`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 ml-auto">
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" className="w-28 sm:w-40 px-4 py-2 bg-slate-50 border border-slate-200 rounded-full text-xs outline-none focus:border-[#00D35A]" />
            <button
              type="button"
              onClick={() => setDraft({ title: "", description: "", category: "work", prompt: "", schedule: DEFAULT_SCHEDULE, timezone: localZone() })}
              className="px-4 py-2 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white text-xs font-semibold whitespace-nowrap"
            >
              New automation
            </button>
          </div>
        </header>

        {toast && <div className="fixed top-20 left-1/2 -translate-x-1/2 z-50 bg-slate-900 text-white text-xs font-semibold px-4 py-2 rounded-full shadow-2xl">{toast}</div>}

        {result && (
          <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4" onClick={() => setResult(null)}>
            <div className="bg-white rounded-3xl max-w-2xl w-full max-h-[85vh] flex flex-col p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
              <div className="flex items-center justify-between gap-4 pb-3 border-b border-slate-100">
                <h2 className="font-bold text-sm text-slate-900">{result.title}</h2>
                <button type="button" onClick={() => setResult(null)} aria-label="Close" className="w-7 h-7 rounded-full hover:bg-slate-100 flex items-center justify-center text-slate-500">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="overflow-y-auto py-4 text-xs text-slate-700 leading-relaxed break-words">
                <Markdown text={result.output} />
              </div>
              {result.conversation_id && (
                <button type="button" onClick={() => router.push(`/chat?conversationId=${result.conversation_id}`)} className="self-end px-5 py-2 rounded-full text-xs font-semibold bg-[#00D35A] hover:bg-[#00be51] text-white">
                  Continue in chat
                </button>
              )}
            </div>
          </div>
        )}

        <main className="flex-1 p-4 sm:p-8 max-w-6xl w-full mx-auto">
          {error && <p className="mb-4 text-sm text-red-700 bg-red-50 border border-red-200 rounded-2xl px-4 py-3">{error}</p>}

          {draft ? (
            <form onSubmit={save} className="max-w-2xl mx-auto bg-white border border-slate-200 rounded-3xl p-6 sm:p-7 space-y-5">
              <h2 className="text-base font-bold text-slate-900">{draft.id ? "Edit automation" : draft.title || "New automation"}</h2>
              <label className="block text-xs font-semibold text-slate-700">
                Name
                <input required minLength={2} maxLength={255} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} className={`${field} mt-1 font-normal`} />
              </label>
              <label className="block text-xs font-semibold text-slate-700">
                What should the agent do?
                <textarea required rows={6} maxLength={20000} value={draft.prompt} onChange={(e) => setDraft({ ...draft, prompt: e.target.value })} className={`${field} mt-1 font-normal leading-relaxed`} />
                {blanks.length > 0 && <span className="block mt-1.5 font-normal text-amber-700">Fill in the parts in brackets first: {blanks.join(", ")}</span>}
              </label>
              <fieldset>
                <legend className="text-xs font-semibold text-slate-700 mb-1">When?</legend>
                <div className="flex flex-wrap items-center gap-2">
                  <select aria-label="How often" value={draft.schedule.kind} onChange={(e) => setSchedule({ kind: e.target.value as Kind })} className={`${field} !w-auto`}>
                    {Object.entries(KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                  </select>
                  {draft.schedule.kind === "weekly" && (
                    <select aria-label="Day" value={draft.schedule.day} onChange={(e) => setSchedule({ day: Number(e.target.value) })} className={`${field} !w-auto`}>
                      {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                    </select>
                  )}
                  {["daily", "weekdays", "weekly"].includes(draft.schedule.kind) && (
                    <input aria-label="Time" type="time" required value={draft.schedule.time} onChange={(e) => setSchedule({ time: e.target.value })} className={`${field} !w-auto`} />
                  )}
                  {draft.schedule.kind === "hours" && (
                    <select aria-label="Hours" value={draft.schedule.hours} onChange={(e) => setSchedule({ hours: Number(e.target.value) })} className={`${field} !w-auto`}>
                      {[2, 3, 4, 6, 8, 12].map((h) => <option key={h} value={h}>{h} hours</option>)}
                    </select>
                  )}
                  {draft.schedule.kind === "cron" && (
                    <input aria-label="Cron" required placeholder="0 9 1 * *" value={draft.schedule.cron} onChange={(e) => setSchedule({ cron: e.target.value })} className={`${field} !w-40 font-mono`} />
                  )}
                </div>
                {draft.schedule.kind !== "manual" && <p className="text-xs text-slate-500 mt-1.5">Times are for {draft.timezone.replace(/_/g, " ")}.</p>}
              </fieldset>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button disabled={saving || blanks.length > 0} className="px-6 py-2.5 rounded-full bg-[#00D35A] hover:bg-[#00be51] text-white text-sm font-semibold disabled:opacity-50">
                  {saving ? "Saving..." : "Save automation"}
                </button>
                <button
                  type="button"
                  disabled={!draft.prompt.trim()}
                  onClick={() => {
                    localStorage.setItem("pending_agent_task", draft.prompt);
                    router.push("/chat");
                  }}
                  className="px-5 py-2.5 rounded-full border border-slate-300 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                >
                  Try once in chat
                </button>
                <button type="button" onClick={() => setDraft(null)} className="px-3 py-2.5 text-sm text-slate-500 hover:text-slate-800">Cancel</button>
              </div>
            </form>
          ) : tab === "my" ? (
            <div className="space-y-3">
              {items === null && !error && <p className="text-sm text-slate-500 text-center py-16">Loading...</p>}
              {mine.map((item) => (
                <article key={item.id} className="bg-white border border-slate-200 rounded-3xl px-5 py-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <div className="flex-1 min-w-[220px]">
                      <h3 className="text-sm font-bold text-slate-900">{item.title}</h3>
                      <p className="text-xs text-slate-500 mt-0.5">
                        {describe(item.schedule_cron)}
                        {item.is_active && item.next_run_at && `. Next: ${when(item.next_run_at)}`}
                        {!item.is_active && ". Paused"}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busyId === item.id || item.last_status === "running"}
                      onClick={() => act(item.id, async () => setResult({ ...(await api.runAutomation(item.id)), title: item.title }))}
                      className="px-4 py-1.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100 disabled:opacity-50"
                    >
                      {busyId === item.id || item.last_status === "running" ? "Working..." : "Run"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setDraft({ id: item.id, title: item.title, description: item.description, category: item.category, prompt: item.prompt_template, schedule: fromCron(item.schedule_cron), timezone: item.timezone })}
                      className="text-xs font-semibold text-slate-600 hover:text-slate-900"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => confirm(`Delete "${item.title}"?`) && act(item.id, async () => api.deleteAutomation(item.id).then(() => say("Deleted")))}
                      className="text-xs font-semibold text-red-600 hover:underline"
                    >
                      Delete
                    </button>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={item.is_active}
                      aria-label={item.is_active ? "Pause" : "Turn on"}
                      onClick={() => act(item.id, async () => {
                        const u = await api.toggleAutomation(item.id);
                        say(u.is_active ? (u.next_run_at ? `On. Next run: ${when(u.next_run_at)}` : "On") : "Paused");
                      })}
                      className={`relative w-11 h-6 rounded-full transition-colors ${item.is_active ? "bg-[#00D35A]" : "bg-slate-300"}`}
                    >
                      <span className={`absolute left-0.5 top-0.5 w-5 h-5 bg-white rounded-full shadow-sm transition-transform ${item.is_active ? "translate-x-5" : ""}`} />
                    </button>
                  </div>
                  {item.last_status === "failed" && <p className="mt-2 text-xs text-red-700">Last run failed{item.last_run_at && ` (${when(item.last_run_at)})`}: {item.last_error}</p>}
                  {item.last_status !== "failed" && item.last_result && (
                    <button type="button" onClick={() => setResult({ title: item.title, output: item.last_result! })} className="mt-2 text-xs font-medium text-[#008f6f] hover:underline">
                      Last result{item.last_run_at && `, ${when(item.last_run_at)}`}
                    </button>
                  )}
                </article>
              ))}
              {items !== null && mine.length === 0 && (
                <div className="text-center py-16 bg-white border border-slate-200 rounded-3xl">
                  <h2 className="font-bold text-slate-900">{q ? "Nothing found" : "No automations yet"}</h2>
                  {!q && <p className="text-sm text-slate-500 mt-1">Start from an idea, or make your own. Results arrive in your chat.</p>}
                  {!q && <button type="button" onClick={() => setTab("work")} className="mt-4 px-5 py-2 rounded-full bg-[#00D35A] text-white text-sm font-semibold">See ideas</button>}
                </div>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {templates.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setDraft({ title: t.title, description: t.description, category: t.category, prompt: t.compiledPrompt, schedule: DEFAULT_SCHEDULE, timezone: localZone() })}
                  className="text-left bg-white border border-slate-200 rounded-3xl p-5 hover:border-emerald-400 hover:shadow-sm transition"
                >
                  <span className="w-10 h-10 rounded-2xl bg-emerald-50 flex items-center justify-center mb-3">{renderTemplateIcon(t.iconName)}</span>
                  <span className="block text-sm font-bold text-slate-900">{t.title}</span>
                  <span className="block text-xs text-slate-500 mt-1 leading-relaxed">{t.description}</span>
                </button>
              ))}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default function AutomationsPage() {
  return (
    <Suspense>
      <AutomationsContent />
    </Suspense>
  );
}
