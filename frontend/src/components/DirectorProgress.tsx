import clsx from "clsx";
import { Check, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

/**
 * Staged "the director is working" panel for long model calls.
 * Shows what the AI is doing step by step, elapsed time and an eased progress bar
 * (never reaches 100% on its own; slows down near the estimate).
 */
export function DirectorProgress({
  title,
  stages,
  estimate,
  className,
}: {
  title: string;
  stages: string[];
  estimate: number; // seconds
  className?: string;
}) {
  const [t0] = useState(() => Date.now());
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, []);
  const elapsed = (now - t0) / 1000;
  const ratio = elapsed / Math.max(1, estimate);
  const pct = Math.min(95, ratio < 1 ? ratio * 85 : 85 + (1 - Math.exp(-(ratio - 1) * 1.5)) * 10);
  const cur = Math.min(stages.length - 1, Math.floor(Math.min(0.999, ratio) * stages.length));
  const left = Math.max(0, Math.round(estimate - elapsed));

  return (
    <div className={clsx("rounded-2xl border border-coffee/20 bg-surface p-5 shadow-card", className)}>
      <div className="flex items-center gap-2">
        <Sparkles className="size-4 animate-pulse text-coffee" />
        <span className="text-sm font-semibold text-coffee">{title}</span>
        <span className="ml-auto text-[12px] tabular-nums text-muted">
          已用 {Math.floor(elapsed)}s · {left > 0 ? `预计还需 ~${left}s` : "马上就好…"}
        </span>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-subtle">
        <div className="h-full rounded-full bg-coffee transition-[width] duration-300" style={{ width: `${pct}%` }} />
      </div>
      <ol className="mt-3 space-y-1.5">
        {stages.map((s, i) => (
          <li
            key={s}
            className={clsx(
              "flex items-center gap-2 text-[13px] transition",
              i < cur ? "text-success" : i === cur ? "font-medium text-coffee" : "text-muted/60",
            )}
          >
            <span
              className={clsx(
                "flex size-4 items-center justify-center rounded-full text-[10px]",
                i < cur ? "bg-success text-surface" : i === cur ? "border-2 border-coffee" : "border border-current",
              )}
            >
              {i < cur ? <Check className="size-2.5" /> : i === cur ? <span className="size-1.5 animate-ping rounded-full bg-coffee" /> : null}
            </span>
            {s}
          </li>
        ))}
      </ol>
    </div>
  );
}
