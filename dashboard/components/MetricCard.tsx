"use client";

import { useState } from "react";

interface MetricCardProps {
  label: string;
  value: string | number | null;
  subtitle?: string;
  trend?: "up" | "down" | "neutral";
  trendValue?: string;
  explanation?: string;
  icon?: string;
}

const trendIcon = { up: "↑", down: "↓", neutral: "→" };
const trendColor = {
  up: "text-emerald-400",
  down: "text-red-400",
  neutral: "text-gray-400",
};

export default function MetricCard({
  label,
  value,
  subtitle,
  trend,
  trendValue,
  explanation,
  icon,
}: MetricCardProps) {
  const [showTip, setShowTip] = useState(false);

  return (
    <div className="bg-[#111827] border border-[#1f2937] rounded-xl p-4 relative">
      <div className="flex items-start justify-between mb-2">
        <div className="flex items-center gap-2">
          {icon && <span className="text-base">{icon}</span>}
          <p className="text-xs text-gray-400 uppercase tracking-wider font-medium">
            {label}
          </p>
        </div>
        {explanation && (
          <div className="relative">
            <button
              onMouseEnter={() => setShowTip(true)}
              onMouseLeave={() => setShowTip(false)}
              className="w-4 h-4 rounded-full bg-gray-700 text-gray-400 text-xs flex items-center justify-center hover:bg-gray-600 hover:text-gray-200 transition-colors"
            >
              ?
            </button>
            {showTip && (
              <div className="absolute right-0 top-6 z-20 w-56 bg-gray-900 border border-gray-700 rounded-lg p-3 shadow-xl text-xs text-gray-300 leading-relaxed">
                {explanation}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="flex items-end gap-2">
        <p className="text-2xl font-bold text-gray-100">
          {value !== null && value !== undefined ? value : "—"}
        </p>
        {trend && trendValue && (
          <span className={`text-sm font-medium pb-0.5 ${trendColor[trend]}`}>
            {trendIcon[trend]} {trendValue}
          </span>
        )}
      </div>

      {subtitle && (
        <p className="text-xs text-gray-500 mt-1">{subtitle}</p>
      )}
    </div>
  );
}
