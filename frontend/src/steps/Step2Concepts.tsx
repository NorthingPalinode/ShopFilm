import clsx from "clsx";
import { AlertTriangle, ArrowRight, Check, Clock, Music, RefreshCw, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { Badge, Button, Card, Palette, inputCls } from "../components/ui";
import { api } from "../lib/api";
import { useProjectAction } from "../lib/hooks";
import type { Concept, ProjectState } from "../lib/types";

const REFINES = ["更温暖清新", "更突出优惠", "更适合小红书", "更适合抖音", "更有校园氛围"];

export default function Step2Concepts({ data, onNext }: { data: ProjectState; onNext: () => void }) {
  const id = data.project.id;
  const rounds = useMemo(() => [...new Set(data.concepts.map((c) => c.round_no))].sort((a, b) => a - b), [data.concepts]);
  const latest = rounds[rounds.length - 1] ?? 0;
  const [viewRound, setViewRound] = useState<number | null>(null);
  const round = viewRound ?? latest;
  const list = data.concepts.filter((c) => c.round_no === round);
  const [custom, setCustom] = useState("");

  const gen = useProjectAction(id, (refine: string) => api.genConcepts(id, refine));
  const proceed = useProjectAction(id, async (c: Concept) => {
    const sameConcept = data.project.selected_concept_id === c.id && data.shots.length > 0;
    await api.selectConcept(id, c.id);
    if (!sameConcept) return api.genStoryboard(id);
    return api.getProject(id);
  });

  if (!data.concepts.length) {
    return (
      <Card className="mx-auto max-w-xl p-10 text-center">
        <Sparkles className="mx-auto size-8 text-ai" />
        <h2 className="mt-4 text-lg font-semibold text-brew">让导演为「{data.brief.name}」构思创意</h2>
        <p className="mt-2 text-sm text-muted">导演会基于你锁定的商品事实，给出 3 个不同方向，并推荐最适合的一个。</p>
        <Button variant="ai" size="lg" className="mt-6" icon={<Sparkles className="size-4" />} loading={gen.isPending} onClick={() => gen.mutate("")}>
          生成 3 个创意方案
        </Button>
      </Card>
    );
  }

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <span className="mr-1 text-sm font-medium text-brew">不太满意？告诉导演往哪调：</span>
        {REFINES.map((r) => (
          <button
            key={r}
            disabled={gen.isPending}
            onClick={() => gen.mutate(r, { onSuccess: () => setViewRound(null) })}
            className="rounded-full border border-line bg-white px-3 py-1 text-[13px] text-brew transition hover:border-ai hover:text-ai disabled:opacity-50"
          >
            {r}
          </button>
        ))}
        <input
          className={clsx(inputCls, "h-8 w-52 py-1 text-[13px]")}
          placeholder="或自己说，如：更活泼一点"
          value={custom}
          onChange={(e) => setCustom(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && custom.trim()) gen.mutate(custom.trim(), { onSuccess: () => (setCustom(""), setViewRound(null)) });
          }}
        />
        {gen.isPending && <Badge tone="ai">导演构思中…</Badge>}
        {rounds.length > 1 && (
          <div className="ml-auto flex items-center gap-1 text-[12px] text-muted">
            历史轮次：
            {rounds.map((r) => (
              <button
                key={r}
                onClick={() => setViewRound(r)}
                className={clsx("rounded-md px-2 py-0.5", r === round ? "bg-brew text-oat" : "hover:bg-oat")}
              >
                第{r}轮
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid gap-5 md:grid-cols-3">
        {list.map((c) => {
          const selected = data.project.selected_concept_id === c.id;
          return (
            <Card
              key={c.id}
              className={clsx("flex flex-col overflow-hidden transition", selected ? "ring-2 ring-ai" : c.is_recommended && "ring-1 ring-ai/30")}
            >
              <div className="relative aspect-[4/3] bg-oat">
                {c.cover_url && <img src={c.cover_url} className="size-full object-cover" alt="" />}
                <div className="absolute left-3 top-3 flex gap-1.5">
                  {c.is_recommended && (
                    <Badge tone="mock">
                      <Sparkles className="size-3" /> 导演推荐
                    </Badge>
                  )}
                  {c.tag && <Badge className="bg-white/90">{c.tag}</Badge>}
                </div>
                {selected && (
                  <span className="absolute right-3 top-3 flex size-7 items-center justify-center rounded-full bg-ai text-white">
                    <Check className="size-4" />
                  </span>
                )}
              </div>
              <div className="flex flex-1 flex-col p-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-lg font-bold text-brew">{c.title}</h3>
                  <span className="flex items-center gap-1 text-[12px] text-muted">
                    <Clock className="size-3" />
                    {c.duration_sec}s
                  </span>
                </div>
                <p className="mt-1.5 text-[13px] leading-relaxed text-brew-soft">{c.theme}</p>
                <dl className="mt-4 space-y-2.5 text-[13px]">
                  <Row k="开场钩子" v={c.hook} />
                  <Row k="脚本" v={c.script_summary} />
                  <div className="flex items-center gap-2">
                    <dt className="w-16 shrink-0 text-muted">视觉风格</dt>
                    <dd className="flex flex-wrap items-center gap-2">
                      <Palette colors={c.style_bible.palette} />
                      <span className="text-brew-soft">
                        {c.style_bible.mood} · {c.style_bible.pace}
                      </span>
                    </dd>
                  </div>
                  <div className="flex items-center gap-2">
                    <dt className="w-16 shrink-0 text-muted">声音</dt>
                    <dd className="flex items-center gap-1 text-brew-soft">
                      <Music className="size-3" />
                      {c.audio_tone}
                    </dd>
                  </div>
                </dl>
                <div className="mt-4 rounded-xl bg-ai-soft/60 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[#5b21b6]">
                  <span className="font-semibold">导演说：</span>
                  {c.director_rationale}
                </div>
                {c.stale && (
                  <div className="mt-3 flex items-center gap-1.5 text-[12px] text-warn">
                    <AlertTriangle className="size-3.5" /> 基于旧版商品信息生成，建议重新生成
                  </div>
                )}
                <div className="mt-auto pt-5">
                  <Button
                    className="w-full"
                    variant={selected ? "primary" : "outline"}
                    icon={<ArrowRight className="size-4" />}
                    loading={proceed.isPending && proceed.variables?.id === c.id}
                    disabled={proceed.isPending}
                    onClick={() => proceed.mutate(c, { onSuccess: onNext })}
                  >
                    {selected && data.shots.length ? "继续看分镜" : "用这个方案拆分镜"}
                  </Button>
                </div>
              </div>
            </Card>
          );
        })}
      </div>
      <div className="mt-4 flex justify-end">
        <Button variant="ghost" size="sm" icon={<RefreshCw className="size-3.5" />} loading={gen.isPending} onClick={() => gen.mutate("", { onSuccess: () => setViewRound(null) })}>
          换一批方案
        </Button>
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-16 shrink-0 text-muted">{k}</dt>
      <dd className="text-brew-soft">{v}</dd>
    </div>
  );
}
