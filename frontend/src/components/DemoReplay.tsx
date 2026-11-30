import { Clapperboard, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import type { JournalEntry, ProjectState } from "../lib/types";
import { aspectCss } from "../lib/production";
import { JournalList } from "./DirectorJournal";
import { Button, Spinner } from "./ui";

/**
 * "看 AI 拍一支": replays a finished project's director journal step by step,
 * then plays the resulting film. Uses real recorded decisions, not a canned animation.
 */
export function DemoReplay({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [proj, setProj] = useState<ProjectState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState(0);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setProj(null);
    setError(null);
    setShown(0);
    (async () => {
      try {
        const list = await api.listProjects();
        for (const p of list.slice(0, 8)) {
          const d = await api.getProject(p.id);
          if (d.preview?.url && (d.project.journal?.length ?? 0) >= 4) {
            if (alive) setProj(d);
            return;
          }
        }
        if (alive) setError("还没有完整走完的作品。先创建一支视频，拍完后再来回放。");
      } catch (e) {
        if (alive) setError(String(e));
      }
    })();
    return () => {
      alive = false;
    };
  }, [open]);

  const entries: JournalEntry[] = proj?.project.journal ?? [];
  const done = proj != null && shown >= entries.length;
  useEffect(() => {
    if (!proj || done) return;
    const id = setTimeout(() => setShown((n) => n + 1), shown === 0 ? 400 : 1500);
    return () => clearTimeout(id);
  }, [proj, shown, done]);
  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth", block: "end" }), [shown]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/50 p-4 backdrop-blur-sm" onClick={onClose}>
      <div className="grid max-h-[90vh] w-full max-w-4xl overflow-hidden rounded-3xl bg-surface shadow-2xl md:grid-cols-[1fr_320px]" onClick={(e) => e.stopPropagation()}>
        <div className="flex min-h-0 flex-col">
          <div className="flex items-center gap-2 border-b border-border-warm px-5 py-3.5">
            <Clapperboard className="size-4 text-coffee" />
            <span className="font-semibold text-coffee">看 AI 拍一支{proj ? `：${proj.brief.name}` : ""}</span>
            <button className="ml-auto rounded-lg p-1 text-muted hover:bg-subtle" onClick={onClose}>
              <X className="size-4" />
            </button>
          </div>
          <div className="min-h-[300px] overflow-y-auto px-6 py-5 scrollbar-thin">
            {error ? (
              <p className="text-sm text-muted">{error}</p>
            ) : !proj ? (
              <div className="flex items-center gap-2 text-sm text-muted">
                <Spinner /> 正在找一支完整的作品…
              </div>
            ) : (
              <>
                <JournalList entries={entries.slice(0, shown)} />
                {!done && (
                  <div className="mt-3 flex items-center gap-2 pl-4 text-[12px] text-coffee">
                    <Spinner className="size-3" /> 导演继续工作中…
                  </div>
                )}
                <div ref={end} />
              </>
            )}
          </div>
          {proj && (
            <div className="flex items-center gap-2 border-t border-border-warm px-5 py-3">
              <Button size="sm" variant="ghost" onClick={() => setShown(entries.length)} disabled={done}>
                跳到成片
              </Button>
              <Link className="studio-primary-link ml-auto text-sm" to={`/p/${proj.project.id}?step=5`}>
                打开这个项目
              </Link>
            </div>
          )}
        </div>
        <div className="flex items-center justify-center bg-ink p-4">
          {proj && done && proj.preview?.url ? (
            <video src={proj.preview.url} className="max-h-[78vh] w-full rounded-2xl object-contain"
              style={{ aspectRatio: aspectCss(proj.preview.aspect_ratio ?? proj.project.aspect_ratio) }} controls autoPlay playsInline />
          ) : (
            <div className="aspect-[9/16] w-full max-w-[260px] rounded-2xl bg-surface/5 p-4 text-center text-[12px] text-subtle/60">
              <div className="mt-[60%]">{proj ? "成片将在手记播完后播放" : ""}</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
