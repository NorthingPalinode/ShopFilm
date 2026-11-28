import { BookOpen, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { StyleBible } from "../lib/types";
import { Palette } from "./ui";

export function StyleBibleButton({ style }: { style: StyleBible }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onDown, true);
    return () => document.removeEventListener("pointerdown", onDown, true);
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex h-8 items-center gap-2 rounded-xl border border-border-warm bg-surface px-2.5 text-[12.5px] font-medium text-coffee transition hover:border-strong hover:bg-canvas"
        title="查看当前项目完整风格规范"
      >
        <Palette colors={style.palette} size={12} />
        <span>风格规范</span>
      </button>

      {open && (
        <div className="absolute right-0 top-[calc(100%+8px)] z-50 w-[360px] max-w-[90vw] rounded-2xl border border-border-warm bg-surface p-4 shadow-xl">
          <div className="mb-3 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[13.5px] font-semibold text-coffee">
              <BookOpen className="size-4 text-coffee" /> Style Bible · 风格规范
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-lg p-1 text-muted transition hover:bg-subtle hover:text-coffee"
              aria-label="关闭"
            >
              <X className="size-4" />
            </button>
          </div>

          <dl className="space-y-2.5 text-[12.5px] leading-relaxed">
            <div className="flex items-center gap-3">
              <dt className="w-12 shrink-0 text-muted">配色</dt>
              <dd className="flex flex-wrap items-center gap-2">
                <Palette colors={style.palette} size={15} />
                <span className="font-mono text-[11px] text-muted">{style.palette.join(" · ")}</span>
              </dd>
            </div>
            <div className="flex items-start gap-3">
              <dt className="w-12 shrink-0 text-muted">情绪</dt>
              <dd className="text-coffee">{style.mood}</dd>
            </div>
            <div className="flex items-start gap-3">
              <dt className="w-12 shrink-0 text-muted">节奏</dt>
              <dd className="text-coffee">{style.pace}</dd>
            </div>
            {style.lighting && (
              <div className="flex items-start gap-3">
                <dt className="w-12 shrink-0 text-muted">光影</dt>
                <dd className="break-words text-secondary">{style.lighting}</dd>
              </div>
            )}
            {style.camera && (
              <div className="flex items-start gap-3">
                <dt className="w-12 shrink-0 text-muted">镜头</dt>
                <dd className="break-words text-secondary">{style.camera}</dd>
              </div>
            )}
          </dl>

          <p className="mt-3 border-t border-border-warm/80 pt-2.5 text-[11.5px] text-muted">
            所有分镜首帧与视频镜头均会自动遵循以上风格规范，确保全片色调与光影统一。
          </p>
        </div>
      )}
    </div>
  );
}
