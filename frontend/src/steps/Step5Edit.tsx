import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Download,
  Film,
  GitCompare,
  Mic,
  Music,
  Pause,
  PenLine,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wand2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { ProjectVideoMenu, ProjectVoiceMenu } from "../components/ProductionControls";
import { Badge, Button, Card, Spinner, errMsg, inputCls, toast } from "../components/ui";
import { api } from "../lib/api";
import { fmtSec, useDebounced, useProjectAction } from "../lib/hooks";
import type { ProjectState, Shot, Task } from "../lib/types";
import { TextRow, useNarrationAction, useShotDraft } from "./Step3Storyboard";
import { GenerationSummary, activeVideo, latestVideo } from "./Step4Generate";

type Tab = "shot" | "text" | "audio" | "export";

export default function Step5Edit({ data }: { data: ProjectState }) {
  const [sel, setSel] = useState(0);
  const [tab, setTab] = useState<Tab>("shot");
  const [seekTo, setSeekTo] = useState<{ t: number; n: number } | null>(null);
  const safeSel = Math.min(sel, Math.max(0, data.shots.length - 1));
  const shot = data.shots[safeSel];

  const pick = (i: number) => {
    setSel(i);
    if (data.shots[i]) setSeekTo({ t: data.shots[i].start, n: Date.now() });
  };

  return (
    <div className="flex flex-col gap-5 lg:flex-row lg:items-start">
      {/* ---------------- Left: Sticky compact preview stage + integrated shot strip */}
      <div className="w-full shrink-0 lg:sticky lg:top-[112px] lg:w-[356px] xl:w-[388px]">
        <Card className="overflow-hidden p-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="text-[13px] font-semibold text-coffee">成片预览</span>
              <Badge tone="neutral">{data.shots.length} 镜 · {data.total_duration.toFixed(1)}s</Badge>
            </div>
            {shot && (
              <span className="truncate text-[12px] text-muted">
                当前：镜头 {safeSel + 1} · {shot.title}
              </span>
            )}
          </div>

          <PreviewPlayer data={data} seekTo={seekTo} onShotChange={setSel} />

          {/* Shot timeline filmstrip directly docked beneath player */}
          <div className="mt-4 border-t border-border-warm/80 pt-3">
            <div className="mb-2 flex items-center justify-between text-[11.5px] text-muted">
              <span>分镜轨道（点击定位）</span>
              <span>同源渲染管线</span>
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin">
              {data.shots.map((s, i) => {
                const v = activeVideo(s);
                const busy = latestVideo(s)?.status === "running" || latestVideo(s)?.status === "pending";
                return (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => pick(i)}
                    className={clsx(
                      "group relative w-[74px] shrink-0 overflow-hidden rounded-xl border-2 text-left transition",
                      i === safeSel
                        ? "border-coffee shadow-md shadow-coffee/20"
                        : "border-transparent opacity-80 hover:border-strong hover:opacity-100",
                    )}
                  >
                    <div className="aspect-[9/16] bg-subtle">
                      {s.keyframe_url && <img src={s.keyframe_url} className="size-full object-cover" alt={s.title} />}
                    </div>
                    <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 via-black/40 to-transparent px-1.5 pb-1 pt-5 text-surface">
                      <div className="truncate text-[10.5px] font-medium leading-tight">
                        {i + 1}. {s.title}
                      </div>
                      <div className="text-[9.5px] text-surface/80">
                        {s.duration_sec.toFixed(1)}s {v ? `· v${v.version_no}` : "· 待生成"}
                      </div>
                    </div>
                    {(s.video_stale || busy) && (
                      <span className="absolute right-1 top-1 rounded-full bg-black/50 p-0.5">
                        {s.video_stale ? <AlertTriangle className="size-3.5 text-warning" /> : <Spinner className="size-3 text-surface" />}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </Card>
      </div>

      {/* ---------------- Right: Spacious Editing Studio */}
      <Card className="min-w-0 flex-1 overflow-hidden">
        <div className="flex border-b border-border-warm bg-canvas/65 px-2 pt-2">
          {(
            [
              ["shot", "单镜重拍", Wand2],
              ["text", "文案与贴片", PenLine],
              ["audio", "配音与音乐", Music],
              ["export", "审核与导出", Film],
            ] as const
          ).map(([k, label, Icon]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={clsx(
                "flex flex-1 items-center justify-center gap-1.5 rounded-t-xl px-3 py-2.5 text-[13px] transition",
                tab === k
                  ? "border-b-2 border-coffee bg-surface font-semibold text-coffee shadow-card"
                  : "text-muted hover:bg-surface/50 hover:text-coffee",
              )}
            >
              <Icon className={clsx("size-3.5", tab === k ? "text-coffee" : "")} />
              <span className="whitespace-nowrap">{label}</span>
            </button>
          ))}
        </div>

        <div className="p-5">
          {tab === "shot" && shot && <ShotPanel key={shot.id} shot={shot} data={data} />}
          {tab === "text" && <TextPanel data={data} selectedIndex={safeSel} onSelectShot={pick} />}
          {tab === "audio" && <AudioPanel data={data} />}
          {tab === "export" && <ExportPanel data={data} />}
        </div>
      </Card>
    </div>
  );
}

// ======================================================================= preview
function PreviewPlayer({
  data,
  seekTo,
  onShotChange,
}: {
  data: ProjectState;
  seekTo: { t: number; n: number } | null;
  onShotChange: (i: number) => void;
}) {
  const id = data.project.id;
  const ref = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const qc = useQueryClient();
  const p = data.preview;
  const rendering = p?.status === "pending" || p?.status === "rendering";
  const url = p?.status === "succeeded" ? p.url : null;
  const [shownUrl, setShownUrl] = useState<string | null>(url);
  const resume = useRef<{ t: number; playing: boolean } | null>(null);

  useEffect(() => {
    if (url && url !== shownUrl) {
      const v = ref.current;
      if (v) resume.current = { t: v.currentTime, playing: !v.paused };
      setShownUrl(url);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url]);

  const trigger = useDebounced(async () => {
    try {
      await api.preview(id);
      qc.invalidateQueries({ queryKey: ["project", id] });
    } catch (e) {
      toast(errMsg(e));
    }
  }, 900);

  useEffect(() => {
    if (data.preview_stale && !rendering) trigger();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.preview_stale, rendering, data.project.updated_at]);

  useEffect(() => {
    if (seekTo && ref.current) {
      ref.current.currentTime = seekTo.t + 0.05;
      ref.current.play().catch(() => undefined);
    }
  }, [seekTo]);

  const idx = Math.max(0, data.shots.findIndex((s) => time >= s.start && time < s.end));
  const lastIdx = useRef(idx);
  useEffect(() => {
    if (idx !== lastIdx.current) {
      lastIdx.current = idx;
      onShotChange(idx);
    }
  }, [idx, onShotChange]);
  const overlay = data.shots[idx]?.overlay_url;

  return (
    <div className="mx-auto w-full max-w-[292px] xl:max-w-[312px]">
      <div className="relative aspect-[9/16] overflow-hidden rounded-[26px] border-[5px] border-ink bg-ink shadow-xl">
        {shownUrl ? (
          <video
            ref={ref}
            src={shownUrl}
            onLoadedMetadata={(e) => {
              const r = resume.current;
              if (!r) return;
              resume.current = null;
              e.currentTarget.currentTime = Math.min(r.t, e.currentTarget.duration || r.t);
              if (r.playing) e.currentTarget.play().catch(() => undefined);
            }}
            className="absolute inset-0 size-full object-cover"
            controls
            playsInline
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            onSeeked={(e) => setTime(e.currentTarget.currentTime)}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-subtle/70">
            {rendering ? "正在合成预览…" : "还没有预览"}
          </div>
        )}
        {overlay && data.preview_stale && <img src={overlay} className="pointer-events-none absolute inset-0 size-full" alt="" />}
        {rendering && (
          <div className="absolute left-1/2 top-3 flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-black/65 px-3 py-1 text-[11.5px] text-surface backdrop-blur-sm">
            <Spinner className="size-3" /> 预览更新中
          </div>
        )}
      </div>
      {p?.warnings?.length ? (
        <div className="mt-2.5 rounded-lg bg-amber-50 px-3 py-2 text-[11.5px] leading-relaxed text-warning">{p.warnings.join("；")}</div>
      ) : null}
      {p?.status === "failed" && <div className="mt-2.5 rounded-lg bg-red-50 px-3 py-2 text-[11.5px] text-danger">{p.error}</div>}
    </div>
  );
}

// ======================================================================= single shot
function ShotPanel({ shot, data }: { shot: Shot; data: ProjectState }) {
  const id = data.project.id;
  const qc = useQueryClient();
  const [chips, setChips] = useState<string[]>([]);
  const [feedback, setFeedback] = useState("");
  const [compare, setCompare] = useState<Task | null>(null);
  const [showPrompt, setShowPrompt] = useState(false);
  const active = activeVideo(shot);
  const latest = latestVideo(shot);
  const busy = latest && (latest.status === "pending" || latest.status === "running");
  const refresh = () => qc.invalidateQueries({ queryKey: ["project", id] });

  const regen = useProjectAction(id, () => api.regenVideo(shot.id, feedback, chips));
  const select = async (t: Task) => {
    try {
      await api.selectVideo(shot.id, t.id);
      setCompare(null);
      refresh();
    } catch (e) {
      toast(errMsg(e));
    }
  };
  const reshoot = async () => {
    try {
      await api.genVideo(shot.id);
      refresh();
    } catch (e) {
      toast(errMsg(e));
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        {/* Left: feedback & retake */}
        <div className="space-y-4">
          <div className="rounded-xl border border-border-warm bg-canvas/40 p-3.5">
            <div className="flex items-center gap-2">
              <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
              <span className="font-semibold text-coffee">{shot.title}</span>
              <span className="ml-auto text-[12px] text-muted">{shot.duration_sec.toFixed(1)}s</span>
            </div>
            <p className="mt-2 text-[13px] leading-relaxed text-secondary">{shot.visual_description_zh}</p>
          </div>

          {shot.video_stale && (
            <div className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-[12px] text-warning">
              <AlertTriangle className="size-4 shrink-0" />
              首帧已更换，当前视频基于旧首帧。
              <Button size="sm" variant="outline" className="ml-auto" onClick={reshoot} disabled={!!busy}>
                按新首帧重拍
              </Button>
            </div>
          )}

          <div>
            <h4 className="mb-2 text-[13px] font-semibold text-coffee">想怎么改这个镜头？</h4>
            <div className="flex flex-wrap gap-1.5">
              {data.edit_chips.map((c) => {
                const on = chips.includes(c);
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setChips(on ? chips.filter((x) => x !== c) : [...chips, c])}
                    className={clsx(
                      "rounded-full border px-2.5 py-1 text-[12px] transition",
                      on ? "border-coffee bg-accent-soft text-coffee font-medium" : "border-border-warm bg-surface text-coffee hover:border-coffee/50",
                    )}
                  >
                    {c}
                  </button>
                );
              })}
            </div>
            <textarea
              className={clsx(inputCls, "mt-2.5 min-h-20 resize-none text-[13px]")}
              placeholder="也可以直接说，例如：让燕麦奶倒入时的分层感更明显一点"
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
            />
            <div className="mt-2.5 flex items-center gap-3">
              <Button
                variant="ai"
                className="flex-1"
                icon={<Sparkles className="size-4" />}
                loading={regen.isPending}
                disabled={!!busy || (!feedback.trim() && !chips.length) || !shot.keyframe_url}
                onClick={() =>
                  regen.mutate(undefined, {
                    onSuccess: () => {
                      setChips([]);
                      setFeedback("");
                    },
                  })
                }
              >
                {busy ? "正在重拍…" : "仅重拍此镜头"}
              </Button>
            </div>
            <ProjectVideoMenu data={data} />
            <p className="mt-1.5 text-[11.5px] text-muted">只会重新生成这一个镜头，其他镜头和历史版本都会完整保留。</p>
          </div>

          <div>
            <button
              type="button"
              className="flex items-center gap-1 text-[12px] text-muted hover:text-coffee"
              onClick={() => setShowPrompt((v) => !v)}
            >
              <ChevronDown className={clsx("size-3.5 transition", showPrompt && "rotate-180")} /> 查看当前视频提示词
            </button>
            {showPrompt && (
              <pre className="mt-2 max-h-44 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2.5 text-[11px] leading-relaxed text-secondary">
                {active?.prompt_used || shot.video_prompt}
              </pre>
            )}
          </div>
        </div>

        {/* Right: version history & compare */}
        <div className="space-y-4">
          {compare && active && (
            <div className="rounded-xl border border-border-warm bg-canvas/30 p-3">
              <div className="mb-2 flex items-center justify-between text-[12px] text-muted">
                <span className="flex items-center gap-1 font-medium text-coffee">
                  <GitCompare className="size-3.5 text-coffee" /> 版本对比
                </span>
                <button type="button" className="hover:text-coffee" onClick={() => setCompare(null)}>
                  收起
                </button>
              </div>
              <CompareView a={active} b={compare} />
              <Button size="sm" className="mt-3 w-full" onClick={() => select(compare)}>
                改用 v{compare.version_no}
              </Button>
            </div>
          )}

          <div>
            <h4 className="mb-2 text-[13px] font-semibold text-coffee">版本记录（{shot.video_versions.length}）</h4>
            <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1 scrollbar-thin">
              {[...shot.video_versions].reverse().map((v) => {
                const isActive = v.id === shot.active_video_task_id;
                return (
                  <div
                    key={v.id}
                    className={clsx("rounded-xl border px-3 py-2.5", isActive ? "border-coffee/40 bg-accent-soft/40" : "border-border-warm bg-surface")}
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-coffee">v{v.version_no}</span>
                      {isActive && <Badge tone="ai">正在使用</Badge>}
                      {v.status !== "succeeded" && (
                        <Badge tone={v.status === "failed" ? "bad" : "ai"}>
                          {v.status === "failed" ? (
                            "失败"
                          ) : (
                            <>
                              <Spinner className="size-3" /> 生成中
                            </>
                          )}
                        </Badge>
                      )}
                      {v.is_mock && <Badge tone="mock">MOCK</Badge>}
                      <span className="ml-auto text-[11px] text-muted">{v.elapsed_sec != null ? fmtSec(v.elapsed_sec) : ""}</span>
                    </div>
                    {v.change_summary && <p className="mt-1.5 text-[12px] leading-relaxed text-secondary">导演改动：{v.change_summary}</p>}
                    {v.feedback && <p className="mt-0.5 text-[11px] text-muted">你的要求：{v.feedback}</p>}
                    {v.status === "failed" && <p className="mt-1 text-[11px] text-danger">{v.error}</p>}
                    {!isActive && v.status === "succeeded" && (
                      <div className="mt-2 flex gap-2">
                        <Button size="sm" variant="outline" icon={<GitCompare className="size-3.5" />} onClick={() => setCompare(v)} disabled={!active}>
                          对比
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => select(v)}>
                          使用此版本
                        </Button>
                      </div>
                    )}
                  </div>
                );
              })}
              {!shot.video_versions.length && <p className="rounded-xl bg-canvas p-3 text-[12px] text-muted">这个镜头还没有生成视频。</p>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function CompareView({ a, b }: { a: Task; b: Task }) {
  const ra = useRef<HTMLVideoElement>(null);
  const rb = useRef<HTMLVideoElement>(null);
  const playBoth = () => {
    [ra.current, rb.current].forEach((v) => {
      if (v) {
        v.currentTime = 0;
        v.play().catch(() => undefined);
      }
    });
  };
  return (
    <div>
      <div className="grid grid-cols-2 gap-2">
        {[
          [a, ra, "当前"],
          [b, rb, "候选"],
        ].map(([t, r, label]) => {
          const task = t as Task;
          return (
            <div key={task.id}>
              <div className="aspect-[9/16] overflow-hidden rounded-lg bg-subtle">
                <video ref={r as React.RefObject<HTMLVideoElement>} src={task.url ?? undefined} className="size-full object-cover" muted playsInline loop />
              </div>
              <div className="mt-1 text-center text-[11px] text-muted">
                {label as string} · v{task.version_no}
              </div>
            </div>
          );
        })}
      </div>
      <Button size="sm" variant="outline" className="mt-2 w-full" onClick={playBoth}>
        同步播放对比
      </Button>
    </div>
  );
}

// ======================================================================= copy & overlays
function TextPanel({
  data,
  selectedIndex,
  onSelectShot,
}: {
  data: ProjectState;
  selectedIndex: number;
  onSelectShot: (i: number) => void;
}) {
  const id = data.project.id;
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 rounded-xl bg-green-50 px-3.5 py-2.5 text-[12px] text-success">
        <CheckCircle2 className="size-4 shrink-0" />
        {data.project.sound_only ? "使用 3–5 字的卖点贴片，片尾展示价格和优惠。" : "修改口播会同步更新字幕和配音。画面短于新配音的镜头会提示重拍。"}
      </div>
      <div className="grid gap-3.5 md:grid-cols-2">
        {data.shots.map((s, i) => (
          <ShotTextEditor
            key={s.id}
            shot={s}
            soundOnly={data.project.sound_only}
            projectId={id}
            active={i === selectedIndex}
            onFocus={() => onSelectShot(i)}
          />
        ))}
      </div>
    </div>
  );
}

function ShotTextEditor({
  shot,
  soundOnly,
  projectId,
  active,
  onFocus,
}: {
  shot: Shot;
  soundOnly: boolean;
  projectId: string;
  active: boolean;
  onFocus: () => void;
}) {
  const { draft, update, error } = useShotDraft(shot, projectId);
  const lim = shot.char_limit;
  return (
    <div
      onClick={onFocus}
      className={clsx(
        "rounded-xl border p-3.5 transition",
        active ? "border-coffee/50 bg-accent-soft/20 ring-1 ring-coffee/15" : "border-border-warm bg-surface hover:border-strong",
      )}
    >
      <div className="mb-2.5 flex items-center gap-2 text-[12px]">
        <Badge tone={active ? "ai" : "brew"}>镜头 {shot.order_index + 1}</Badge>
        <span className="truncate font-semibold text-coffee">{shot.title}</span>
        <span className="ml-auto shrink-0 text-muted">
          {shot.tts_stale ? "待配音定时" : `${shot.duration_sec.toFixed(1)}s`}{!soundOnly && ` · ≤${lim} 字`}
        </span>
      </div>
      <div className="space-y-2">
        {!soundOnly && <TextRow
          label="口播字幕"
          value={draft.narration_text}
          limit={lim}
          onChange={(v) => update({ narration_text: v, subtitle_text: v })}
        />}
        {shot.shot_type !== "outro" ? (
          <TextRow label="画面贴片" value={draft.overlay_badge_text} limit={soundOnly ? 5 : 10} onChange={(v) => update({ overlay_badge_text: v })} placeholder={soundOnly ? "如现切鲜果" : "可选，如 ¥22"} />
        ) : (
          <p className="rounded-lg bg-canvas px-2.5 py-1.5 text-[11px] text-muted">
            片尾价格卡自动读取「商品事实锁」中的商品名、价格与优惠。
          </p>
        )}
      </div>
      {error && <p className="mt-1.5 text-[12px] text-danger">{error}</p>}
    </div>
  );
}

// ======================================================================= voice & bgm (clean dedicated tab)
function AudioPanel({ data }: { data: ProjectState }) {
  const id = data.project.id;
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm });
  const patch = useProjectAction(id, (bgm_id: string) => api.patchProject(id, { bgm_id }), { success: "已切换背景音乐，预览将自动更新" });
  const voiceAction = useNarrationAction(id);
  const retake = data.shots.filter((shot) => shot.video_too_short).map((shot) => shot.order_index + 1);
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);

  const toggle = (url: string, bid: string) => {
    audio.current?.pause();
    if (playing === bid) return setPlaying(null);
    const a = new Audio(url);
    a.volume = 0.55;
    a.onended = () => setPlaying(null);
    audio.current = a;
    a.play().catch(() => undefined);
    setPlaying(bid);
  };
  useEffect(() => () => audio.current?.pause(), []);

  return (
    <div className="space-y-5">
      {/* Voice settings with GlideSelect */}
      {!data.project.sound_only && <div className="rounded-xl border border-border-warm bg-canvas/45 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Mic className="size-4 text-coffee" />
            <h4 className="text-[13.5px] font-semibold text-coffee">AI 口播配音</h4>
            <span className="text-[11.5px] text-muted">切换音色、语气或语速后，左侧预览会自动重新合成</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <ProjectVoiceMenu data={data} />
            <Button size="sm" variant="outline" loading={voiceAction.isPending && !voiceAction.variables} disabled={voiceAction.isPending} onClick={() => voiceAction.mutate(false)}>重新配音</Button>
            <Button size="sm" variant="outline" loading={voiceAction.isPending && !!voiceAction.variables} disabled={voiceAction.isPending} onClick={() => voiceAction.mutate(true)}>扩充口播并配音</Button>
          </div>
        </div>
        {retake.length > 0 && <p className="text-sm text-warning">镜头 {retake.join("、")} 的视频短于新配音，请在视频生成页重拍。</p>}
      </div>}

      {/* BGM grid: clean 2-column cards, no vertical text squishing */}
      <div>
        <div className="mb-3 flex items-center justify-between">
          <h4 className="flex items-center gap-1.5 text-[13.5px] font-semibold text-coffee">
            <Music className="size-4 text-coffee" /> 背景音乐
          </h4>
          {!data.project.sound_only && <span className="text-[11.5px] text-muted">人声出现时自动闪避压低音乐音量</span>}
        </div>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {(bgm.data ?? []).map((b) => {
            const active = data.project.bgm_id === b.id;
            const isPlaying = playing === b.id;
            return (
              <div
                key={b.id}
                role="button"
                tabIndex={0}
                onClick={() => !active && patch.mutate(b.id)}
                onKeyDown={(e) => {
                  if ((e.key === "Enter" || e.key === " ") && !active) {
                    e.preventDefault();
                    patch.mutate(b.id);
                  }
                }}
                title={b.license}
                className={clsx(
                  "flex items-center gap-3 rounded-xl border px-3.5 py-3 transition cursor-pointer",
                  active
                    ? "border-coffee bg-accent-soft/35 ring-1 ring-coffee/20"
                    : "border-border-warm bg-surface hover:border-strong hover:bg-canvas/40",
                )}
              >
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    toggle(b.url, b.id);
                  }}
                  className={clsx(
                    "flex size-9 shrink-0 items-center justify-center rounded-full transition",
                    isPlaying ? "bg-coffee text-surface shadow-sm" : "bg-subtle text-coffee hover:bg-strong",
                  )}
                  title={isPlaying ? "停止试听" : "试听音乐"}
                >
                  {isPlaying ? <Pause className="size-4" /> : <Play className="ml-0.5 size-4" />}
                </button>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-[13.5px] font-semibold text-coffee">{b.title}</span>
                    {active && <CheckCircle2 className="size-4 shrink-0 text-coffee" />}
                  </div>
                  <div className="mt-0.5 truncate text-[12px] text-muted">{b.mood || b.author}</div>
                </div>
                <span className="shrink-0 rounded-md bg-canvas px-2 py-0.5 text-[10.5px] text-muted">CC BY 4.0</span>
              </div>
            );
          })}
        </div>
        <p className="mt-3 text-[11px] leading-relaxed text-muted">
          配乐来源：Kevin MacLeod (incompetech.com) · Creative Commons: By Attribution 4.0，可商用署名。悬停曲目可查看完整署名信息。
        </p>
      </div>
    </div>
  );
}

// ======================================================================= review & export
function ExportPanel({ data }: { data: ProjectState }) {
  const id = data.project.id;
  const sig = useMemo(
    () => JSON.stringify([data.project.updated_at, data.shots.map((s) => [s.active_video_task_id, s.subtitle_text, s.narration_text, s.duration_sec])]),
    [data],
  );
  const cl = useQuery({ queryKey: ["checklist", id, sig], queryFn: () => api.checklist(id) });
  const [appearance, setAppearance] = useState(false);
  const exp = useProjectAction(id, () => api.export(id, { appearance }));
  const job = data.export;
  const exporting = job?.status === "pending" || job?.status === "rendering";
  const blocking = (cl.data?.items ?? []).filter((i) => i.blocking && !i.ok);
  const canExport = !!cl.data && blocking.length === 0 && appearance && !exporting;
  const isMock = data.providers.video.is_mock;

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      {/* Left: Checklist + Export action */}
      <div className="space-y-4">
        <div className="rounded-xl border border-border-warm p-4">
          <div className="mb-3 flex items-center justify-between">
            <h4 className="flex items-center gap-1.5 text-[13.5px] font-semibold text-coffee">
              <ShieldCheck className="size-4 text-coffee" /> 导演成片审核清单
            </h4>
            <Button variant="ghost" size="sm" icon={<RefreshCw className="size-3.5" />} onClick={() => cl.refetch()}>
              重新检查
            </Button>
          </div>
          <div className="space-y-1.5">
            {(cl.data?.items ?? []).map((it) =>
              it.manual ? (
                <label key={it.key} className="flex cursor-pointer items-start gap-2.5 rounded-xl bg-canvas px-3 py-2.5 text-[13px]">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-4 accent-[#16A34A]"
                    checked={appearance}
                    onChange={(e) => setAppearance(e.target.checked)}
                  />
                  <span>
                    <span className="font-medium text-coffee">{it.label}</span>
                    <span className="block text-[11px] text-muted">{it.detail}</span>
                  </span>
                </label>
              ) : (
                <div key={it.key} className="flex items-start gap-2.5 rounded-xl px-2.5 py-1.5 text-[13px]">
                  {it.ok ? (
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" />
                  ) : (
                    <AlertTriangle className={clsx("mt-0.5 size-4 shrink-0", it.blocking ? "text-danger" : "text-warning")} />
                  )}
                  <span className="min-w-0 flex-1">
                    <span className="text-coffee">{it.label}</span>
                    <Badge className="ml-1.5" tone="neutral">
                      系统判定
                    </Badge>
                    {it.detail && <span className={clsx("block text-[11px]", it.ok ? "text-muted" : "text-danger")}>{it.detail}</span>}
                  </span>
                </div>
              ),
            )}
            {cl.isLoading && <Spinner />}
          </div>
        </div>

        {isMock && (
          <div className="rounded-xl bg-accent-soft px-3.5 py-2.5 text-[12px] text-coffee">当前视频为 MOCK 演示，导出文件名带 _MOCK，仅用于联调。</div>
        )}

        <div>
          <Button
            size="lg"
            className="w-full"
            icon={<Download className="size-4" />}
            loading={exp.isPending || exporting}
            disabled={!canExport}
            onClick={() => exp.mutate(undefined)}
          >
            {exporting ? "正在合成 1080×1920 成片…" : "导出 1080×1920 MP4 成片"}
          </Button>
          {!appearance && <p className="mt-1.5 text-center text-[11.5px] text-muted">请先勾选上方「商品外观与实物一致」确认框</p>}
        </div>

        {job && (
          <div className="rounded-xl border border-border-warm bg-canvas/30 p-3.5">
            {job.status === "succeeded" && job.url ? (
              <div className="flex flex-col items-center gap-3 sm:flex-row">
                <video src={job.url} controls className="aspect-[9/16] w-36 shrink-0 rounded-lg bg-ink" />
                <div className="min-w-0 flex-1 space-y-2 text-[12.5px]">
                  <div className="font-semibold text-coffee">成片已导出就绪</div>
                  <div className="text-muted">1080×1920 · {job.duration_sec?.toFixed(1)}s · H.264 / AAC</div>
                  {job.warnings.length > 0 && <p className="text-[12px] text-warning">{job.warnings.join("；")}</p>}
                  <a
                    className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-coffee px-4 text-[13px] font-medium text-surface shadow-sm hover:bg-[#5A3726]"
                    href={api.downloadUrl(job.id)}
                  >
                    <Download className="size-3.5" /> 下载 MP4 成片
                  </a>
                </div>
              </div>
            ) : job.status === "failed" ? (
              <p className="text-[12px] text-danger">导出失败：{job.error}</p>
            ) : (
              <p className="flex items-center gap-2 text-[12px] text-muted">
                <Spinner /> 正在烧录贴片、混音并编码…
              </p>
            )}
          </div>
        )}
      </div>

      {/* Right: dual-platform publish pack + generation record */}
      <div className="space-y-4">
        <PublishPackPanel data={data} />
        <GenerationSummary data={data} />
      </div>
    </div>
  );
}

function PublishPackPanel({ data }: { data: ProjectState }) {
  const id = data.project.id;
  const gen = useProjectAction(id, () => api.publishPack(id));
  const [platform, setPlatform] = useState<"douyin" | "xiaohongshu">("douyin");
  const savedPack = data.project.publish_pack;
  const dual = savedPack && "douyin" in savedPack && "xiaohongshu" in savedPack ? savedPack : null;
  const legacy = Boolean(savedPack) && !dual;
  const pack = dual?.[platform];
  const ratio = platform === "douyin" ? "9:16" : "3:4";
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast("已复制", "info");
    } catch {
      toast("复制失败，请手动选择文本");
    }
  };
  return (
    <div className="rounded-xl border border-border-warm p-4">
      <div className="flex items-center gap-2">
        <span className="text-[13.5px] font-semibold text-coffee">双平台发布包</span>
        <span className="text-[11px] text-muted">标题 · 正文 · 话题 · 封面</span>
        <Button size="sm" variant={dual ? "ghost" : "ai"} className="ml-auto" loading={gen.isPending} onClick={() => gen.mutate(undefined)}>
          {dual ? "重新生成" : legacy ? "生成双平台版本" : "一键生成"}
        </Button>
      </div>
      {dual && (
        <div className="mt-3 flex gap-4 border-b border-border-warm" aria-label="发布平台">
          {(["douyin", "xiaohongshu"] as const).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === platform}
              className={clsx("-mb-px border-b-[3px] px-1.5 pb-1.5 text-[13px] font-semibold", key === platform ? "border-coffee text-ink" : "border-transparent text-muted")}
              onClick={() => setPlatform(key)}
            >
              {key === "douyin" ? "抖音" : "小红书"}
            </button>
          ))}
        </div>
      )}
      {legacy && <p className="mt-3 text-[12px] text-muted">这是旧版单平台文案，点「生成双平台版本」同时生成抖音和小红书两套。</p>}
      {pack && (
        <div className="mt-3 space-y-3 text-[13px]">
          <div className="space-y-1.5">
            {pack.titles.map((t) => (
              <div key={t} className="flex items-center gap-2 rounded-lg bg-canvas px-2.5 py-1.5">
                <span className="flex-1 text-coffee">{t}</span>
                <button type="button" className="text-[12px] text-coffee hover:underline" onClick={() => copy(t)}>
                  复制
                </button>
              </div>
            ))}
          </div>
          <div className="rounded-lg bg-canvas px-2.5 py-2">
            <p className="whitespace-pre-wrap leading-relaxed text-secondary">{pack.body}</p>
            <p className="mt-1.5 text-coffee">{pack.hashtags.map((h) => "#" + h).join(" ")}</p>
            <button
              type="button"
              className="mt-1.5 text-[12px] text-coffee hover:underline"
              onClick={() => copy(`${pack.body}\n\n${pack.hashtags.map((h) => "#" + h).join(" ")}`)}
            >
              复制正文 + 话题
            </button>
          </div>
          {pack.cover_url && (
            <div className="flex items-end gap-3">
              <img src={pack.cover_url} className={clsx("w-28 rounded-lg object-cover shadow", platform === "douyin" ? "aspect-[9/16] w-20" : "aspect-[3/4]")} alt={`${ratio} 封面`} />
              <a className="text-[12px] font-medium text-coffee hover:underline" href={pack.cover_url} download>
                下载 {ratio} 封面
              </a>
            </div>
          )}
          <p className="text-[11px] text-muted">
            {pack.issues.length ? `已自动去掉 ${pack.issues.length} 处不合规表述：${pack.issues.join("；")}` : "已通过商品事实锁与广告法极限词检查"}
          </p>
        </div>
      )}
    </div>
  );
}
