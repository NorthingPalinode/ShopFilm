import clsx from "clsx";
import { Loader2 } from "lucide-react";
import { useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from "react";

type Variant = "primary" | "ai" | "outline" | "ghost" | "danger";

export function Button({
  variant = "primary",
  size = "md",
  loading,
  icon,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
}) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 rounded-xl font-medium transition-all select-none whitespace-nowrap",
        "disabled:opacity-45 disabled:cursor-not-allowed active:scale-[0.98]",
        size === "sm" && "h-8 px-3 text-[13px]",
        size === "md" && "h-10 px-4 text-sm",
        size === "lg" && "h-12 px-6 text-[15px]",
        (variant === "primary" || variant === "ai") && "bg-coffee text-on-coffee hover:bg-coffee-hover shadow-sm",
        variant === "outline" && "border border-border-warm bg-surface text-coffee hover:border-strong hover:bg-canvas",
        variant === "ghost" && "text-secondary hover:bg-subtle/60",
        variant === "danger" && "text-danger hover:bg-red-50",
        className,
      )}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return <div className={clsx("rounded-lg border border-border-warm bg-surface shadow-card", className)}>{children}</div>;
}

export function Badge({
  tone = "neutral",
  className,
  children,
}: {
  tone?: "neutral" | "ai" | "ok" | "warn" | "bad" | "brew" | "mock";
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium leading-5 whitespace-nowrap",
        tone === "neutral" && "bg-subtle text-secondary",
        tone === "ai" && "bg-accent-soft text-coffee",
        tone === "ok" && "bg-green-50 text-success",
        tone === "warn" && "bg-amber-50 text-warning",
        tone === "bad" && "bg-red-50 text-danger",
        tone === "brew" && "bg-coffee text-subtle",
        tone === "mock" && "bg-coffee text-surface",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Label({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="mb-1.5 flex items-center justify-between gap-2">
      <span className="text-[13px] font-medium text-coffee">{children}</span>
      {hint}
    </div>
  );
}

export const inputCls =
  "w-full rounded-xl border border-border-warm bg-surface px-3 py-2 text-sm text-ink outline-none transition placeholder:text-muted/70 focus:border-coffee focus:ring-2 focus:ring-coffee/15";

export function Counter({ value, limit }: { value: string; limit: number }) {
  const n = [...(value || "")].length;
  return <span className={clsx("text-[11px] tabular-nums", n > limit ? "text-danger font-semibold" : "text-muted")}>{n}/{limit}</span>;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx("size-4 animate-spin", className)} />;
}

export function Palette({ colors, size = 14 }: { colors: string[]; size?: number }) {
  return (
    <div className="flex items-center -space-x-1">
      {colors.map((c, i) => (
        <span key={i} className="rounded-full ring-2 ring-surface" style={{ background: c, width: size, height: size }} title={c} />
      ))}
    </div>
  );
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <div className="max-h-[85vh] w-full max-w-2xl overflow-auto rounded-2xl bg-surface p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-coffee">{title}</h3>
          <button className="rounded-lg px-2 py-1 text-muted hover:bg-subtle" onClick={onClose}>
            关闭
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- toast
type Toast = { id: number; text: string; tone: "error" | "info" };
let listeners: ((t: Toast[]) => void)[] = [];
let toasts: Toast[] = [];
let seq = 0;

export function toast(text: string, tone: Toast["tone"] = "error") {
  const t = { id: ++seq, text, tone };
  toasts = [...toasts, t];
  listeners.forEach((l) => l(toasts));
  setTimeout(() => {
    toasts = toasts.filter((x) => x.id !== t.id);
    listeners.forEach((l) => l(toasts));
  }, 4200);
}

export function Toaster() {
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => {
    listeners.push(setItems);
    return () => {
      listeners = listeners.filter((l) => l !== setItems);
    };
  }, []);
  return (
    <div className="pointer-events-none fixed bottom-6 left-1/2 z-[60] flex -translate-x-1/2 flex-col items-center gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          className={clsx(
            "pointer-events-auto max-w-md rounded-xl px-4 py-2.5 text-sm shadow-lg",
            t.tone === "error" ? "bg-danger text-surface" : "bg-coffee text-subtle",
          )}
        >
          {t.text}
        </div>
      ))}
    </div>
  );
}

export const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));
