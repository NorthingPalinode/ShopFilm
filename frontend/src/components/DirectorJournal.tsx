import clsx from "clsx";
import { BookOpenText, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { JournalEntry } from "../lib/types";

const STEP_NAME = ["", "商品", "创意", "分镜", "视频", "成片"];

export function JournalList({ entries, compact }: { entries: JournalEntry[]; compact?: boolean }) {
  return (
    <ol className="relative space-y-3 border-l border-border-warm pl-4">
      {entries.map((e, i) => (
        <li key={i} className="relative">
          <span className="absolute -left-[21px] top-1.5 size-2.5 rounded-full border-2 border-surface bg-coffee shadow" />
          <div className="flex items-center gap-2 text-[11px] text-muted">
            <span className="rounded bg-subtle px-1.5 py-px text-secondary">{STEP_NAME[e.step] ?? ""}</span>
            {e.t && <span>{new Date(e.t).toLocaleTimeString()}</span>}
          </div>
          <div className="mt-1 flex gap-2.5">
            <p className={clsx("flex-1 leading-relaxed text-coffee", compact ? "text-[12.5px]" : "text-[13px]")}>{e.text}</p>
            {e.image && <img src={e.image} className="h-14 w-10 shrink-0 rounded-md object-cover shadow-sm" alt="" />}
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Floating "导演手记" drawer: what the AI decided and why, updated live. */
export function DirectorJournal({ entries, live }: { entries: JournalEntry[]; live: boolean }) {
  const [open, setOpen] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const seen = useRef(entries.length);
  useEffect(() => {
    if (live) setOpen(true);
  }, [live]);
  useEffect(() => {
    if (open) end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    if (open) seen.current = entries.length;
  }, [entries.length, open]);
  const unread = open ? 0 : Math.max(0, entries.length - seen.current);
  if (!entries.length) return null;

  return (
    <>
      {!open && (
        <button
          onClick={() => setOpen(true)}
          className="mobile-nav-lift fixed bottom-6 right-6 z-40 flex items-center gap-2 rounded-full bg-coffee px-4 py-2.5 text-[13px] text-subtle shadow-xl hover:bg-secondary"
        >
          <BookOpenText className="size-4" />
          导演手记
          {unread > 0 && <span className="rounded-full bg-coffee px-1.5 text-[11px] text-surface">{unread}</span>}
        </button>
      )}
      {open && (
        <aside className="mobile-nav-lift fixed bottom-6 right-6 z-40 flex max-h-[70vh] w-[360px] max-w-[calc(100vw-32px)] flex-col rounded-2xl border border-border-warm bg-surface shadow-2xl">
          <div className="flex items-center gap-2 border-b border-border-warm px-4 py-3">
            <BookOpenText className="size-4 text-coffee" />
            <span className="text-sm font-semibold text-coffee">导演手记</span>
            {live && <span className="size-2 animate-pulse rounded-full bg-coffee" />}
            <span className="text-[11px] text-muted">AI 每一步的决定与理由</span>
            <button className="ml-auto rounded-lg p-1 text-muted hover:bg-subtle" onClick={() => setOpen(false)}>
              <X className="size-4" />
            </button>
          </div>
          <div className="overflow-y-auto px-5 py-4 scrollbar-thin">
            <JournalList entries={entries} compact />
            <div ref={end} />
          </div>
        </aside>
      )}
    </>
  );
}
