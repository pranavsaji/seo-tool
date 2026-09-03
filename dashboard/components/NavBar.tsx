"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  TrendingUp,
  ShieldCheck,
  FileText,
  Users,
  Sparkles,
  MessageCircle,
  ChevronLeft,
  Zap,
} from "lucide-react";

interface NavBarProps {
  domain?: string;
}

const NAV_ITEMS = [
  { href: "", label: "Overview", icon: LayoutDashboard },
  { href: "/rankings", label: "Rankings", icon: TrendingUp },
  { href: "/audit", label: "Technical Audit", icon: ShieldCheck },
  { href: "/content", label: "Content", icon: FileText },
  { href: "/competitors", label: "Competitors", icon: Users },
  { href: "/ai-visibility", label: "AI Visibility", icon: Sparkles },
  { href: "/chat", label: "Chat with AI", icon: MessageCircle },
];

export default function NavBar({ domain }: NavBarProps) {
  const pathname = usePathname();
  const base = domain ? `/sites/${domain}` : "";

  return (
    <aside className="w-60 shrink-0 bg-[#111827] border-r border-[#1f2937] flex flex-col min-h-screen sticky top-0">
      {/* Logo */}
      <div className="px-5 py-5 border-b border-[#1f2937]">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg bg-indigo-600 flex items-center justify-center">
            <Zap className="w-4 h-4 text-white" />
          </div>
          <Link
            href="/sites"
            className="text-sm font-bold text-gray-100 hover:text-indigo-400 transition-colors"
          >
            SEO Intelligence
          </Link>
        </div>
        {domain && (
          <p className="mt-2 text-xs text-gray-500 truncate pl-9">{domain}</p>
        )}
      </div>

      {/* Nav items */}
      {domain && (
        <nav className="flex-1 px-3 py-4 space-y-0.5">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const fullHref = `${base}${href}`;
            const isActive =
              href === ""
                ? pathname === base || pathname === `${base}/`
                : pathname.startsWith(fullHref);

            return (
              <Link
                key={href}
                href={fullHref}
                className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all ${
                  isActive
                    ? "bg-indigo-600/20 text-indigo-300 border border-indigo-600/30 font-medium"
                    : "text-gray-400 hover:bg-[#1a2235] hover:text-gray-200 border border-transparent"
                }`}
              >
                <Icon
                  className={`w-4 h-4 shrink-0 ${
                    isActive ? "text-indigo-400" : "text-gray-500"
                  }`}
                />
                {label}
              </Link>
            );
          })}
        </nav>
      )}

      {/* Bottom */}
      <div className="px-4 py-4 border-t border-[#1f2937]">
        <Link
          href="/sites"
          className="flex items-center gap-2 text-xs text-gray-500 hover:text-gray-300 transition-colors"
        >
          <ChevronLeft className="w-3 h-3" />
          All Sites
        </Link>
      </div>
    </aside>
  );
}
