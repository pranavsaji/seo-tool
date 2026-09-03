interface AlertBadgeProps {
  severity: string;
  label?: string;
}

const severityConfig: Record<string, { classes: string; icon: string }> = {
  critical: {
    classes: "bg-red-950 text-red-300 border border-red-700",
    icon: "🔴",
  },
  high: {
    classes: "bg-orange-950 text-orange-300 border border-orange-700",
    icon: "🟠",
  },
  medium: {
    classes: "bg-yellow-950 text-yellow-300 border border-yellow-700",
    icon: "🟡",
  },
  low: {
    classes: "bg-gray-800 text-gray-300 border border-gray-700",
    icon: "⚪",
  },
};

export default function AlertBadge({ severity, label }: AlertBadgeProps) {
  const key = severity.toLowerCase();
  const cfg = severityConfig[key] ?? severityConfig.low;
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium ${cfg.classes}`}
    >
      <span className="text-[10px]">{cfg.icon}</span>
      {label ?? severity.toUpperCase()}
    </span>
  );
}
