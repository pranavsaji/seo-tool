interface ScoreCardProps {
  label: string;
  score: number | null;
  maxScore?: number;
  size?: "sm" | "md" | "lg";
}

function scoreColor(score: number | null): string {
  if (score === null) return "text-slate-400";
  if (score >= 75) return "text-green-400";
  if (score >= 50) return "text-yellow-400";
  return "text-red-400";
}

function scoreBg(score: number | null): string {
  if (score === null) return "bg-slate-800 border-slate-600";
  if (score >= 75) return "bg-green-950 border-green-800";
  if (score >= 50) return "bg-yellow-950 border-yellow-800";
  return "bg-red-950 border-red-800";
}

export default function ScoreCard({
  label,
  score,
  maxScore = 100,
  size = "md",
}: ScoreCardProps) {
  const sizeClasses = {
    sm: "p-3",
    md: "p-4",
    lg: "p-6",
  };
  const numberSize = {
    sm: "text-2xl",
    md: "text-3xl",
    lg: "text-5xl",
  };

  return (
    <div className={`rounded-lg border ${scoreBg(score)} ${sizeClasses[size]} text-center`}>
      <p className="text-xs text-slate-400 uppercase tracking-wider mb-1">{label}</p>
      <p className={`font-bold ${numberSize[size]} ${scoreColor(score)}`}>
        {score !== null ? Math.round(score) : "—"}
      </p>
      <p className="text-xs text-slate-500 mt-1">/ {maxScore}</p>
    </div>
  );
}
