"use client";

import { useEffect, useRef } from "react";

interface ScoreGaugeProps {
  score: number | null;
  size?: number;
  label?: string;
  showLabel?: boolean;
}

function getColor(score: number): string {
  if (score >= 70) return "#10b981"; // green
  if (score >= 40) return "#f59e0b"; // yellow
  return "#ef4444"; // red
}

function getAdjective(score: number): string {
  if (score >= 90) return "Excellent";
  if (score >= 70) return "Healthy";
  if (score >= 50) return "Fair";
  if (score >= 30) return "Needs Work";
  return "Critical";
}

export default function ScoreGauge({ score, size = 160, label, showLabel = true }: ScoreGaugeProps) {
  const arcRef = useRef<SVGCircleElement>(null);

  const safeScore = score ?? 0;
  const radius = (size / 2) - 12;
  const circumference = 2 * Math.PI * radius;
  // Only show 75% of the circle (270 degrees) for a gauge look
  const gaugeFraction = 0.75;
  const gaugeCircumference = circumference * gaugeFraction;
  const offset = gaugeCircumference - (safeScore / 100) * gaugeCircumference;
  const color = getColor(safeScore);
  const adjective = getAdjective(safeScore);

  // Rotation: start from bottom-left (135deg)
  const rotation = 135;

  useEffect(() => {
    const el = arcRef.current;
    if (!el) return;
    el.style.strokeDashoffset = String(gaugeCircumference);
    const raf = requestAnimationFrame(() => {
      el.style.transition = "stroke-dashoffset 1s ease-out";
      el.style.strokeDashoffset = String(offset);
    });
    return () => cancelAnimationFrame(raf);
  }, [gaugeCircumference, offset]);

  if (score === null) {
    return (
      <div
        className="flex flex-col items-center justify-center"
        style={{ width: size, height: size }}
      >
        <div
          className="rounded-full border-4 border-dashed border-gray-700 flex items-center justify-center"
          style={{ width: size - 8, height: size - 8 }}
        >
          <span className="text-gray-500 text-xs text-center px-2">Not analyzed yet</span>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-1">
      <div style={{ position: "relative", width: size, height: size }}>
        <svg
          width={size}
          height={size}
          style={{ transform: `rotate(${rotation}deg)` }}
        >
          {/* Background track */}
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke="#1f2937"
            strokeWidth={10}
            strokeDasharray={`${gaugeCircumference} ${circumference}`}
            strokeLinecap="round"
          />
          {/* Score arc */}
          <circle
            ref={arcRef}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={color}
            strokeWidth={10}
            strokeDasharray={`${gaugeCircumference} ${circumference}`}
            strokeDashoffset={gaugeCircumference}
            strokeLinecap="round"
            style={{ filter: `drop-shadow(0 0 6px ${color}60)` }}
          />
        </svg>
        {/* Center content */}
        <div
          style={{
            position: "absolute",
            top: "50%",
            left: "50%",
            transform: "translate(-50%, -50%)",
            textAlign: "center",
            marginTop: -4,
          }}
        >
          <div className="text-3xl font-bold" style={{ color, lineHeight: 1 }}>
            {safeScore}
          </div>
          <div className="text-xs text-gray-400 mt-1">/ 100</div>
        </div>
      </div>
      {showLabel && (
        <div className="text-center">
          <div className="text-sm font-semibold" style={{ color }}>
            {adjective}
          </div>
          {label && <div className="text-xs text-gray-500 mt-0.5">{label}</div>}
        </div>
      )}
    </div>
  );
}
