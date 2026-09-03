"use client";

import { useState, useRef, useEffect } from "react";
import { useParams } from "next/navigation";
import NavBar from "@/components/NavBar";
import { chat } from "@/lib/api";
import type { ChatMessage } from "@/lib/api";
import { Send, MessageCircle, Brain, User, Sparkles } from "lucide-react";

// ── Quick actions ─────────────────────────────────────────────────────────────

const QUICK_ACTIONS = [
  { label: "What should I work on this week?", icon: "🎯" },
  { label: "Why did my traffic drop?", icon: "📉" },
  { label: "Find my quick wins", icon: "⚡" },
  { label: "Analyze my competitors", icon: "🔍" },
  { label: "How can I improve my rankings?", icon: "📈" },
  { label: "What keywords should I target?", icon: "🔑" },
];

const SUGGESTION_CHIPS = [
  "What should I work on this week?",
  "Why did my traffic drop?",
  "Find my quick wins",
  "How can I rank higher?",
];

// ── Message renderer ──────────────────────────────────────────────────────────

function formatMessage(content: string): React.ReactNode {
  // Simple markdown-like formatting for AI messages
  const lines = content.split("\n");
  return (
    <div className="space-y-1.5">
      {lines.map((line, i) => {
        if (line.startsWith("**") && line.endsWith("**")) {
          return (
            <p key={i} className="font-semibold text-gray-100">
              {line.slice(2, -2)}
            </p>
          );
        }
        if (line.startsWith("- ") || line.startsWith("• ")) {
          return (
            <p key={i} className="flex gap-2">
              <span className="text-indigo-400 shrink-0">•</span>
              <span>{formatInline(line.slice(2))}</span>
            </p>
          );
        }
        if (/^\d+\./.test(line)) {
          const match = line.match(/^(\d+)\.\s*(.*)$/);
          if (match) {
            return (
              <p key={i} className="flex gap-2">
                <span className="text-indigo-400 font-bold shrink-0">{match[1]}.</span>
                <span>{formatInline(match[2])}</span>
              </p>
            );
          }
        }
        if (line === "") return <div key={i} className="h-1" />;
        return <p key={i}>{formatInline(line)}</p>;
      })}
    </div>
  );
}

function formatInline(text: string): React.ReactNode {
  // Bold: **text**
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? (
          <strong key={i} className="font-semibold text-gray-100">
            {part.slice(2, -2)}
          </strong>
        ) : (
          <span key={i}>{part}</span>
        )
      )}
    </>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export default function ChatPage() {
  const params = useParams();
  const domain = decodeURIComponent(params.domain as string);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function sendMessage(text?: string) {
    const messageText = (text ?? input).trim();
    if (!messageText || loading) return;

    const userMsg: ChatMessage = { role: "user", content: messageText };
    const history = [...messages, userMsg];
    setMessages(history);
    setInput("");
    setLoading(true);
    setError(null);

    // Reset textarea height
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }

    try {
      const resp = await chat(domain, messageText, history);
      const cleaned = resp.history
        .filter((m) => typeof m.content === "string")
        .map((m) => ({ role: m.role, content: m.content as string }));
      setMessages(cleaned);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get a response. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  function handleKey(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendMessage();
    }
  }

  function handleTextareaChange(e: React.ChangeEvent<HTMLTextAreaElement>) {
    setInput(e.target.value);
    // Auto-resize
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px";
  }

  const isEmpty = messages.length === 0 && !loading;

  return (
    <div className="flex min-h-screen bg-[#0a0f1e]">
      <NavBar domain={domain} />

      <div className="flex-1 flex overflow-hidden" style={{ height: "100vh" }}>
        {/* Main chat area */}
        <div className="flex-1 flex flex-col">
          {/* Header */}
          <div className="px-6 py-4 border-b border-[#1f2937] bg-[#111827] shrink-0">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-xl bg-indigo-600/30 border border-indigo-600/40 flex items-center justify-center">
                <Brain className="w-5 h-5 text-indigo-400" />
              </div>
              <div>
                <h1 className="text-base font-bold text-gray-100">SEO Brain</h1>
                <p className="text-xs text-gray-500">{domain} — Ask me anything in plain English</p>
              </div>
              <div className="ml-auto flex items-center gap-1.5">
                <div className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                <span className="text-xs text-gray-500">Online</span>
              </div>
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
            {/* Empty state */}
            {isEmpty && (
              <div className="flex flex-col items-center justify-center h-full text-center py-12 fade-in">
                <div className="w-16 h-16 rounded-2xl bg-indigo-900/40 border border-indigo-800/40 flex items-center justify-center mb-4">
                  <MessageCircle className="w-8 h-8 text-indigo-400" />
                </div>
                <h2 className="text-lg font-semibold text-gray-200 mb-2">
                  Ask me anything about your SEO
                </h2>
                <p className="text-gray-500 text-sm mb-8 max-w-sm">
                  I have full context about {domain} — your rankings, issues, competitors, and opportunities. No jargon, just clear answers.
                </p>
                {/* Suggestion chips */}
                <div className="flex flex-wrap gap-2 justify-center max-w-lg">
                  {SUGGESTION_CHIPS.map((chip) => (
                    <button
                      key={chip}
                      onClick={() => void sendMessage(chip)}
                      className="px-4 py-2 bg-[#111827] border border-[#1f2937] hover:border-indigo-600/50 hover:bg-indigo-900/20 rounded-xl text-sm text-gray-300 transition-all"
                    >
                      {chip}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Messages list */}
            {messages.map((msg, i) => {
              const isUser = msg.role === "user";
              return (
                <div
                  key={i}
                  className={`flex gap-3 ${isUser ? "flex-row-reverse" : "flex-row"} fade-in`}
                >
                  {/* Avatar */}
                  <div
                    className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                      isUser
                        ? "bg-indigo-600/30 border border-indigo-600/40"
                        : "bg-[#111827] border border-[#1f2937]"
                    }`}
                  >
                    {isUser ? (
                      <User className="w-4 h-4 text-indigo-300" />
                    ) : (
                      <Brain className="w-4 h-4 text-indigo-400" />
                    )}
                  </div>

                  {/* Bubble */}
                  <div
                    className={`max-w-[75%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                      isUser
                        ? "bg-indigo-600 text-white rounded-tr-sm"
                        : "bg-[#111827] border border-[#1f2937] text-gray-300 rounded-tl-sm"
                    }`}
                  >
                    {!isUser && (
                      <p className="text-xs text-indigo-400 font-semibold mb-2 flex items-center gap-1">
                        <Sparkles className="w-3 h-3" /> SEO Brain
                      </p>
                    )}
                    {isUser ? (
                      <p>{msg.content}</p>
                    ) : (
                      formatMessage(msg.content)
                    )}
                  </div>
                </div>
              );
            })}

            {/* Loading dots */}
            {loading && (
              <div className="flex gap-3 fade-in">
                <div className="w-8 h-8 rounded-xl bg-[#111827] border border-[#1f2937] flex items-center justify-center shrink-0 mt-0.5">
                  <Brain className="w-4 h-4 text-indigo-400" />
                </div>
                <div className="bg-[#111827] border border-[#1f2937] rounded-2xl rounded-tl-sm px-5 py-4">
                  <div className="flex gap-1.5 items-center">
                    <span className="loading-dot w-2 h-2 rounded-full bg-indigo-400 inline-block" />
                    <span className="loading-dot w-2 h-2 rounded-full bg-indigo-400 inline-block" />
                    <span className="loading-dot w-2 h-2 rounded-full bg-indigo-400 inline-block" />
                  </div>
                </div>
              </div>
            )}

            {/* Error */}
            {error && (
              <div className="bg-red-950/60 border border-red-800 rounded-xl px-4 py-3 text-sm text-red-300">
                {error}
              </div>
            )}

            <div ref={bottomRef} />
          </div>

          {/* Input bar */}
          <div className="px-6 py-4 border-t border-[#1f2937] bg-[#111827] shrink-0">
            <div className="flex gap-3 items-end">
              <div className="flex-1 bg-[#0a0f1e] border border-[#1f2937] rounded-xl overflow-hidden focus-within:border-indigo-500 transition-colors">
                <textarea
                  ref={textareaRef}
                  value={input}
                  onChange={handleTextareaChange}
                  onKeyDown={handleKey}
                  placeholder="Ask about your SEO… (Enter to send, Shift+Enter for new line)"
                  rows={1}
                  className="w-full bg-transparent px-4 py-3 text-sm text-gray-100 placeholder-gray-600 resize-none focus:outline-none"
                  style={{ minHeight: "44px", maxHeight: "120px" }}
                />
              </div>
              <button
                onClick={() => void sendMessage()}
                disabled={loading || !input.trim()}
                className="w-11 h-11 bg-indigo-600 hover:bg-indigo-500 disabled:bg-gray-800 disabled:text-gray-600 text-white rounded-xl flex items-center justify-center transition-colors shrink-0"
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-gray-600 mt-2 text-center">
              Enter to send · Shift+Enter for new line
            </p>
          </div>
        </div>

        {/* Right sidebar: Quick actions */}
        <div className="w-64 shrink-0 border-l border-[#1f2937] bg-[#111827] flex flex-col hidden lg:flex">
          <div className="px-4 py-4 border-b border-[#1f2937]">
            <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider">
              Quick Questions
            </p>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
            {QUICK_ACTIONS.map((action) => (
              <button
                key={action.label}
                onClick={() => void sendMessage(action.label)}
                disabled={loading}
                className="w-full text-left px-3 py-2.5 rounded-xl bg-[#0a0f1e] border border-[#1f2937] hover:border-indigo-600/40 hover:bg-indigo-900/10 text-xs text-gray-400 hover:text-gray-200 transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-start gap-2"
              >
                <span className="shrink-0 mt-0.5">{action.icon}</span>
                <span>{action.label}</span>
              </button>
            ))}
          </div>
          <div className="p-4 border-t border-[#1f2937]">
            <p className="text-xs text-gray-600 text-center leading-relaxed">
              I have full context about {domain} and your SEO data. Ask me anything.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
