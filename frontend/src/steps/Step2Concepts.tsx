import clsx from "clsx";
import { AlertTriangle, ArrowRight, Check, Clapperboard, Clock, Music, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { DirectorProgress } from "../components/DirectorProgress";
import GlideSelect from "../components/GlideSelect";
import { ProfileMenu } from "../components/ProductionControls";
import { Badge, Button, Card, Palette, inputCls } from "../components/ui";
import { api } from "../lib/api";
import { useProjectAction } from "../lib/hooks";
import type { Concept, ProjectState } from "../lib/types";

const SHOT_COUNT_OPTIONS = [3, 4, 5, 6, 7, 8].map((n) => ({ value: String(n), label: n + " 镜" }));

const REFINES = ["更温暖清新", "更突出优惠", "更适合小红书", "更适合抖音", "更有校园氛围"];

export default function Step2Concepts({ data, onNext }: { data: ProjectState; onNext: () => void }) {
  const id = data.project.id;
  const rounds = useMemo(() => [...new Set(data.concepts.map((c) => c.round_no))].sort((a, b) => a - b), [data.concepts]);
  const latest = rounds[rounds.length - 1] ?? 0;
  const [viewRound, setViewRound] = useState<number | null>(null);
  const round = viewRound ?? latest;
  const list = data.concepts.filter((c) => c.round_no === round);
  const [custom, setCustom] = useState("");
  const [shotCount, setShotCount] = useState(data.project.target_shot_count || 4);

  useEffect(() => {
    setShotCount(data.project.target_shot_count || 4);
  }, [data.project.target_shot_count]);

  const gen = useProjectAction(id, (refine: string) => api.genConcepts(id, refine));
  const patchCount = useProjectAction(id, (n: number) => api.patchProject(id, { target_shot_count: n }));
  const proceed = useProjectAction(id, async (c: Concept) => {
    const sameConcept = data.project.selected_concept_id === c.id && data.shots.length > 0 && data.shots.length === shotCount;
    await api.selectConcept(id, c.id);
    if (!sameConcept) return api.genStoryboard(id, shotCount);
    return api.getProject(id);
  });

  // Auto-continue: arriving here with locked facts and no concepts starts the director right away.
  const autoStarted = useRef(false);
  useEffect(() => {
    if (!data.concepts.length && data.brief.is_locked && !autoStarted.current && !data.project.autopilot?.running) {
      autoStarted.current = true;
      gen.mutate("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (
    proceed.isPending &&
    proceed.variables &&
    !(data.project.selected_concept_id === proceed.variables.id && data.shots.length === shotCount)
  ) {
    return (
      <DirectorProgress
        className="mx-auto max-w-xl"
        title={`导演正在把「${proceed.variables.title}」拆成 ${shotCount} 个分镜`}
        estimate={35}
        stages={[
          "梳理钩子 → 过程 → 成品 → 收尾的节奏",
          "为每个镜头设计画面、运镜与参考图策略",
          "写口播与字幕（说人话，不夸大）",
          "核对价格与优惠是否与事实锁一致",
          "先配音，按真实语速对齐每个镜头的时长",
        ]}
      />
    );
  }

  if (!data.concepts.length) {
    return gen.isPending ? (
      <DirectorProgress
        className="mx-auto max-w-xl"
        title={`导演正在为「${data.brief.name}」构思创意`}
        estimate={25}
        stages={[
          "读一遍你锁定的商品事实与卖点",
          "对比小红书 / 抖音上同类内容的常见打法",
          "构思 3 个差异化方向，并挑出推荐方案",
          "为每个方案定下配色、光线与声音基调",
          "绘制方案封面",
        ]}
      />
    ) : (
      <Card className="mx-auto max-w-xl p-10 text-center">
        <Sparkles className="mx-auto size-8 text-coffee" />
        <h2 className="studio-panel-title mt-4 text-xl font-bold text-coffee wrap-anywhere">让导演为「{data.brief.name}」构思创意</h2>
        <p className="mt-2 text-sm text-muted">导演会基于你锁定的商品事实，给出 3 个不同方向，并推荐最适合的一个。</p>
        <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
          <ProfileMenu slot="llm" />
          <Button variant="ai" icon={<Sparkles className="size-4" />} loading={gen.isPending} onClick={() => gen.mutate("")}>
            {data.project.template_id ? "应用模板" : "生成 3 个创意方案"}
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      {/* Primary visual focus at top: 3 creative concept cards */}
      <div className="grid gap-5 md:grid-cols-3">
        {list.map((c, idx) => {
          const selected = data.project.selected_concept_id === c.id;
          return (
            <Card
              key={c.id}
              className={clsx(
                "flex flex-col overflow-hidden transition",
                selected ? "ring-2 ring-coffee shadow-lg shadow-coffee/10" : c.is_recommended && "ring-1 ring-coffee/40",
              )}
            >
              {/* Dedicated top banner: zero overlap with cover image text/tags/dots, larger readable typography */}
              <div
                className={clsx(
                  "flex items-center justify-between px-4 py-2.5",
                  c.is_recommended
                    ? "bg-gradient-to-r from-coffee to-[#8b5cf6] text-surface"
                    : "border-b border-border-warm/80 bg-canvas/85 text-secondary",
                )}
              >
                {c.is_recommended ? (
                  <span className="inline-flex items-center gap-1.5 text-[14px] font-bold tracking-wide">
                    <Sparkles className="size-4" />
                    导演推荐
                  </span>
                ) : (
                  <span className="text-[13px] font-medium text-muted">备选方向 {idx + 1}</span>
                )}
                <div className="flex items-center gap-2">
                  <span className={clsx("inline-flex items-center gap-1 text-[12px]", c.is_recommended ? "text-surface/90" : "text-muted")}>
                    <Clock className="size-3.5" />
                    {c.duration_sec}s
                  </span>
                  {selected && (
                    <span
                      className={clsx(
                        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-semibold",
                        c.is_recommended ? "bg-surface text-coffee" : "bg-coffee text-surface",
                      )}
                    >
                      <Check className="size-3" /> 已选
                    </span>
                  )}
                </div>
              </div>

              {/* Cover image: clean 3:4 frame with NO duplicate tag or overlapping badges */}
              <div className={clsx("relative bg-subtle", data.project.aspect_ratio === "16:9" ? "aspect-video" : "aspect-[3/4]")}>
                {c.cover_url ? (
                  <img src={c.cover_url} className="size-full object-cover" alt={c.title} />
                ) : (
                  <div className="flex size-full items-center justify-center text-sm text-muted">{c.tag || c.title}</div>
                )}
              </div>

              <div className="flex flex-1 flex-col p-5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="studio-panel-title text-lg font-bold text-coffee wrap-anywhere">{c.title}</h3>
                  {!c.cover_url && c.tag && <Badge>{c.tag}</Badge>}
                </div>
                <p className="mt-1.5 text-[13px] leading-relaxed text-secondary">{c.theme}</p>
                <dl className="mt-4 space-y-2.5 text-[13px]">
                  <Row k="开场钩子" v={c.hook} />
                  <Row k="脚本" v={c.script_summary} />
                  <div className="flex items-center gap-2">
                    <dt className="w-16 shrink-0 text-muted">视觉风格</dt>
                    <dd className="flex flex-wrap items-center gap-2">
                      <Palette colors={c.style_bible.palette} />
                      <span className="text-secondary">
                        {c.style_bible.mood} · {c.style_bible.pace}
                      </span>
                    </dd>
                  </div>
                  <div className="flex items-center gap-2">
                    <dt className="w-16 shrink-0 text-muted">声音</dt>
                    <dd className="flex items-center gap-1 text-secondary">
                      <Music className="size-3" />
                      {c.audio_tone}
                    </dd>
                  </div>
                </dl>
                <div className="mt-4 rounded-xl bg-accent-soft/60 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-[#5A3726]">
                  <span className="font-semibold">导演说：</span>
                  {c.director_rationale}
                </div>
                {c.stale && (
                  <div className="mt-3 flex items-center gap-1.5 text-[12px] text-warning">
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
                    {selected && data.shots.length === shotCount ? "继续看分镜" : `用这个方案拆 ${shotCount} 个分镜`}
                  </Button>
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Bottom control dock: refine directions + model + target shot count */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 text-[13px] font-semibold text-coffee">不太满意？往哪微调：</span>
          {REFINES.map((r) => (
            <button
              key={r}
              type="button"
              disabled={gen.isPending}
              onClick={() => gen.mutate(r, { onSuccess: () => setViewRound(null) })}
              className="rounded-full border border-border-warm bg-canvas/70 px-3 py-1 text-[12.5px] text-coffee transition hover:border-coffee hover:bg-accent-soft/50 hover:text-coffee disabled:opacity-50"
            >
              {r}
            </button>
          ))}
          <input
            className={clsx(inputCls, "h-8 w-56 py-1 text-[12.5px]")}
            placeholder="或自己说，如：更活泼一点（回车生效）"
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && custom.trim()) gen.mutate(custom.trim(), { onSuccess: () => (setCustom(""), setViewRound(null)) });
            }}
          />
          {gen.isPending && <Badge tone="ai">导演构思中…</Badge>}
          {rounds.length > 1 && (
            <div className="ml-auto flex items-center gap-1 text-[12px] text-muted">
              轮次：
              {rounds.map((r) => (
                <button
                  key={r}
                  type="button"
                  onClick={() => setViewRound(r)}
                  className={clsx("rounded-md px-2 py-0.5 transition", r === round ? "bg-coffee text-subtle" : "hover:bg-subtle")}
                >
                  第{r}轮
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border-warm/80 pt-3">
          <ProfileMenu slot="llm" />
          <div className="inline-flex items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-[12px] font-medium text-muted">
              <Clapperboard className="size-3.5 text-coffee" />
              拆分镜头数
            </span>
            <GlideSelect
              options={SHOT_COUNT_OPTIONS}
              value={String(shotCount)}
              onChange={(v) => {
                const n = Number(v);
                setShotCount(n);
                patchCount.mutate(n);
              }}
              ariaLabel="拆分镜头数"
              size="sm"
              menuWidth={186}
              placement="top"
            />
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto"
            icon={<RefreshCw className="size-3.5" />}
            loading={gen.isPending}
            onClick={() => gen.mutate("", { onSuccess: () => setViewRound(null) })}
          >
            换一批方案
          </Button>
        </div>
      </Card>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-16 shrink-0 text-muted">{k}</dt>
      <dd className="text-secondary">{v}</dd>
    </div>
  );
}
