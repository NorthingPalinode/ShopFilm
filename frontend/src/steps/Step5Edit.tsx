import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertTriangle, CheckCircle2, ChevronDown, Circle, Download, Film, GitCompare, Music, PenLine, RefreshCw, ShieldCheck, Sparkles, Wand2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Card, Spinner, errMsg, inputCls, toast } from "../components/ui";
import { api } from "../lib/api";
import { fmtSec, useDebounced, useProjectAction } from "../lib/hooks";
import type { ProjectState, Shot, Task } from "../lib/types";
import { TextRow, charLimit, useShotDraft } from "./Step3Storyboard";
import { CostPanel, activeVideo, latestVideo } from "./Step4Generate";

const CHIPS = ["画面更明亮自然", "动作更缓慢丝滑", "特写拉近商品", "突出桂花细节", "背景更干净简约"];
type Tab = "shot" | "text" | "export";

export default function Step5Edit({ data }: { data: ProjectState }) {
  const [sel, setSel] = useState(0);
  const [tab, setTab] = useState<Tab>("shot");
  const [seekTo, setSeekTo] = useState<{ t: number; n: number } | null>(null);
  const shot = data.shots[Math.min(sel, data.shots.length - 1)];

  const pick = (i: number) => {
    setSel(i);
    setSeekTo({ t: data.shots[i].start, n: Date.now() });
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_440px]">
      <div className="flex flex-col items-center">
        <PreviewPlayer data={data} seekTo={seekTo} onShotChange={setSel} />
        <div className="mt-5 flex w-full max-w-3xl gap-3 overflow-x-auto pb-2 scrollbar-thin">
          {data.shots.map((s, i) => {
            const v = activeVideo(s);
            return (
              <button
                key={s.id}
                onClick={() => pick(i)}
                className={clsx(
                  "relative w-24 shrink-0 overflow-hidden rounded-xl border-2 transition",
                  i === sel ? "border-ai shadow-lg shadow-ai/20" : "border-transparent opacity-80 hover:opacity-100",
                )}
              >
                <div className="aspect-[9/16] bg-oat">{s.keyframe_url && <img src={s.keyframe_url} className="size-full object-cover" alt="" />}</div>
                <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 to-transparent px-1.5 pb-1 pt-4 text-left text-[11px] text-white">
                  {i + 1}. {s.title}
                  <div className="text-[10px] opacity-80">
                    {s.duration_sec}s {v ? `· v${v.version_no}` : "· 未生成"}
                  </div>
                </div>
                {(s.video_stale || latestVideo(s)?.status === "running" || latestVideo(s)?.status === "pending") && (
                  <span className="absolute right-1 top-1">
                    {s.video_stale ? <AlertTriangle className="size-4 text-warn" /> : <Spinner className="text-white" />}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <Card className="h-fit overflow-hidden">
        <div className="flex border-b border-line bg-cream/60">
          {(
            [
              ["shot", "单镜修改", Wand2],
              ["text", "文案与贴片", PenLine],
              ["export", "审核与导出", Film],
            ] as const
          ).map(([k, label, Icon]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={clsx(
                "flex flex-1 items-center justify-center gap-1.5 py-3 text-[13px] transition",
                tab === k ? "border-b-2 border-brew bg-white font-semibold text-brew" : "text-muted hover:text-brew",
              )}
            >
              <Icon className="size-3.5" />
              {label}
            </button>
          ))}
        </div>
        <div className="p-5">
          {tab === "shot" && shot && <ShotPanel key={shot.id} shot={shot} data={data} />}
          {tab === "text" && <TextPanel data={data} />}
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
  useEffect(() => {
    if (url) setShownUrl(url);
  }, [url]);

  // Auto-refresh the preview when its inputs change (cheap: no generation calls).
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
    <div className="w-full max-w-[380px]">
      <div className="relative aspect-[9/16] overflow-hidden rounded-[28px] border-[6px] border-ink bg-ink shadow-2xl">
        {shownUrl ? (
          <video
            ref={ref}
            key={shownUrl}
            src={shownUrl}
            className="absolute inset-0 size-full object-cover"
            controls
            playsInline
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            onSeeked={(e) => setTime(e.currentTarget.currentTime)}
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-oat/70">
            {rendering ? "正在合成预览…" : "还没有预览"}
          </div>
        )}
        {/* Same PNG that will be burned into the export */}
        {overlay && <img src={overlay} className="pointer-events-none absolute inset-0 size-full" alt="" />}
        {rendering && (
          <div className="absolute left-1/2 top-3 flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-black/60 px-3 py-1 text-[12px] text-white">
            <Spinner className="size-3" /> 预览更新中
          </div>
        )}
      </div>
      <div className="mt-2 flex items-center justify-between px-1 text-[12px] text-muted">
        <span>
          总时长 {data.total_duration}s · 字幕与贴片和导出成片使用同一张图
        </span>
        {p?.status === "failed" && <span className="text-bad">预览失败</span>}
      </div>
      {p?.warnings?.length ? (
        <div className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-[12px] text-warn">{p.warnings.join("；")}</div>
      ) : null}
      {p?.status === "failed" && <div className="mt-2 rounded-lg bg-red-50 px-3 py-2 text-[12px] text-bad">{p.error}</div>}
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
    <div className="space-y-5">
      <div className="flex items-center gap-2">
        <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
        <span className="font-semibold text-brew">{shot.title}</span>
        <span className="ml-auto text-[12px] text-muted">{shot.duration_sec}s</span>
      </div>
      <p className="text-[13px] leading-relaxed text-brew-soft">{shot.visual_description_zh}</p>

      {shot.video_stale && (
        <div className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-[12px] text-warn">
          <AlertTriangle className="size-4 shrink-0" />
          首帧已更换，当前视频基于旧首帧。
          <Button size="sm" variant="outline" className="ml-auto" onClick={reshoot} disabled={!!busy}>
            按新首帧重拍
          </Button>
        </div>
      )}

      {compare && active && (
        <div className="rounded-xl border border-line p-3">
          <div className="mb-2 flex items-center justify-between text-[12px] text-muted">
            <span className="flex items-center gap-1">
              <GitCompare className="size-3.5" /> 版本对比
            </span>
            <button className="hover:text-brew" onClick={() => setCompare(null)}>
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
        <h4 className="mb-2 text-[13px] font-semibold text-brew">想怎么改这个镜头？</h4>
        <div className="flex flex-wrap gap-1.5">
          {CHIPS.map((c) => {
            const on = chips.includes(c);
            return (
              <button
                key={c}
                onClick={() => setChips(on ? chips.filter((x) => x !== c) : [...chips, c])}
                className={clsx(
                  "rounded-full border px-2.5 py-1 text-[12px] transition",
                  on ? "border-ai bg-ai-soft text-ai" : "border-line bg-white text-brew hover:border-ai/50",
                )}
              >
                {c}
              </button>
            );
          })}
        </div>
        <textarea
          className={clsx(inputCls, "mt-2.5 min-h-16 resize-none text-[13px]")}
          placeholder="也可以直接说，例如：让燕麦奶倒入时的分层感更明显一点"
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
        />
        <Button
          variant="ai"
          className="mt-2.5 w-full"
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
        <p className="mt-1.5 text-[11px] text-muted">只会重新生成这一个镜头，其他镜头和旧版本都会保留。</p>
      </div>

      <div>
        <h4 className="mb-2 text-[13px] font-semibold text-brew">版本记录</h4>
        <div className="space-y-2">
          {[...shot.video_versions].reverse().map((v) => {
            const isActive = v.id === shot.active_video_task_id;
            return (
              <div key={v.id} className={clsx("rounded-xl border px-3 py-2.5", isActive ? "border-ai/40 bg-ai-soft/40" : "border-line")}>
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-brew">v{v.version_no}</span>
                  {isActive && <Badge tone="ai">正在使用</Badge>}
                  {v.status !== "succeeded" && (
                    <Badge tone={v.status === "failed" ? "bad" : "ai"}>
                      {v.status === "failed" ? "失败" : (
                        <>
                          <Spinner className="size-3" /> 生成中
                        </>
                      )}
                    </Badge>
                  )}
                  {v.is_mock && <Badge tone="mock">MOCK</Badge>}
                  <span className="ml-auto text-[11px] text-muted">{v.elapsed_sec != null ? fmtSec(v.elapsed_sec) : ""}</span>
                </div>
                {v.change_summary && <p className="mt-1.5 text-[12px] leading-relaxed text-brew-soft">导演改动：{v.change_summary}</p>}
                {v.feedback && <p className="mt-0.5 text-[11px] text-muted">你的要求：{v.feedback}</p>}
                {v.status === "failed" && <p className="mt-1 text-[11px] text-bad">{v.error}</p>}
                {!isActive && v.status === "succeeded" && (
                  <div className="mt-2 flex gap-2">
                    <Button size="sm" variant="outline" icon={<GitCompare className="size-3.5" />} onClick={() => setCompare(v)} disabled={!active}>
                      与当前对比
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => select(v)}>
                      使用此版本
                    </Button>
                  </div>
                )}
              </div>
            );
          })}
          {!shot.video_versions.length && <p className="text-[12px] text-muted">这个镜头还没有生成视频。</p>}
        </div>
      </div>

      <div>
        <button className="flex items-center gap-1 text-[12px] text-muted hover:text-brew" onClick={() => setShowPrompt((v) => !v)}>
          <ChevronDown className={clsx("size-3.5 transition", showPrompt && "rotate-180")} /> 查看专业提示词
        </button>
        {showPrompt && (
          <pre className="mt-2 max-h-44 overflow-auto whitespace-pre-wrap rounded-lg bg-cream p-2.5 text-[11px] leading-relaxed text-brew-soft">
            {active?.prompt_used || shot.video_prompt}
          </pre>
        )}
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
              <div className="aspect-[9/16] overflow-hidden rounded-lg bg-oat">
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
function TextPanel({ data }: { data: ProjectState }) {
  const id = data.project.id;
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm });
  const patch = useProjectAction(id, (bgm_id: string) => api.patchProject(id, { bgm_id }));
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const toggle = (url: string, bid: string) => {
    audio.current?.pause();
    if (playing === bid) return setPlaying(null);
    audio.current = new Audio(url);
    audio.current.volume = 0.6;
    audio.current.play().catch(() => undefined);
    setPlaying(bid);
  };
  useEffect(() => () => audio.current?.pause(), []);

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-2 rounded-xl bg-green-50 px-3 py-2.5 text-[12px] text-ok">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
        修改字幕和贴片不需要重拍视频，左侧预览几秒内刷新；口播修改后会自动重新配音。
      </div>
      {data.shots.map((s) => (
        <ShotTextEditor key={s.id} shot={s} projectId={id} />
      ))}
      <div>
        <h4 className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-brew">
          <Music className="size-3.5" /> 背景音乐
        </h4>
        <div className="space-y-2">
          {(bgm.data ?? []).map((b) => (
            <div
              key={b.id}
              className={clsx(
                "flex items-center gap-2 rounded-xl border px-3 py-2",
                data.project.bgm_id === b.id ? "border-brew bg-oat/40" : "border-line",
              )}
            >
              <button className="flex flex-1 items-center gap-2 text-left text-[13px] text-brew" onClick={() => patch.mutate(b.id)}>
                {data.project.bgm_id === b.id ? <CheckCircle2 className="size-4 text-ok" /> : <Circle className="size-4 text-muted" />}
                {b.title}
                <span className="text-[11px] text-muted">{b.license}</span>
              </button>
              <Button size="sm" variant="ghost" onClick={() => toggle(b.url, b.id)}>
                {playing === b.id ? "停止" : "试听"}
              </Button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ShotTextEditor({ shot, projectId }: { shot: Shot; projectId: string }) {
  const { draft, update, error } = useShotDraft(shot, projectId);
  const lim = charLimit(draft.duration_sec);
  return (
    <div className="rounded-xl border border-line p-3">
      <div className="mb-2 flex items-center gap-2 text-[12px]">
        <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
        <span className="text-brew">{shot.title}</span>
        <span className="ml-auto text-muted">
          {draft.duration_sec}s · 上限 {lim} 字
        </span>
      </div>
      <div className="space-y-2">
        <TextRow label="字幕" value={draft.subtitle_text} limit={lim} onChange={(v) => update({ subtitle_text: v })} />
        <TextRow label="口播" value={draft.narration_text} limit={lim} onChange={(v) => update({ narration_text: v })} />
        {shot.shot_type !== "outro" && (
          <TextRow label="贴片" value={draft.overlay_badge_text} limit={10} onChange={(v) => update({ overlay_badge_text: v })} placeholder="可选" />
        )}
        {shot.shot_type === "outro" && <p className="text-[11px] text-muted">片尾价格卡自动读取「商品事实锁」中的商品名、价格与优惠。</p>}
      </div>
      {error && <p className="mt-1.5 text-[12px] text-bad">{error}</p>}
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
    <div className="space-y-5">
      <div>
        <h4 className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-brew">
          <ShieldCheck className="size-4 text-caramel" /> 导演成片审核清单
        </h4>
        <div className="space-y-1.5">
          {(cl.data?.items ?? []).map((it) =>
            it.manual ? (
              <label key={it.key} className="flex cursor-pointer items-start gap-2.5 rounded-xl bg-cream px-3 py-2.5 text-[13px]">
                <input type="checkbox" className="mt-0.5 size-4 accent-[#16A34A]" checked={appearance} onChange={(e) => setAppearance(e.target.checked)} />
                <span>
                  <span className="text-brew">{it.label}</span>
                  <span className="block text-[11px] text-muted">{it.detail}</span>
                </span>
              </label>
            ) : (
              <div key={it.key} className="flex items-start gap-2.5 rounded-xl px-3 py-2 text-[13px]">
                {it.ok ? (
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" />
                ) : (
                  <AlertTriangle className={clsx("mt-0.5 size-4 shrink-0", it.blocking ? "text-bad" : "text-warn")} />
                )}
                <span>
                  <span className="text-brew">{it.label}</span>
                  <Badge className="ml-1.5" tone="neutral">
                    系统判定
                  </Badge>
                  {it.detail && <span className={clsx("block text-[11px]", it.ok ? "text-muted" : "text-bad")}>{it.detail}</span>}
                </span>
              </div>
            ),
          )}
          {cl.isLoading && <Spinner />}
        </div>
      </div>

      {isMock && (
        <div className="rounded-xl bg-ai-soft px-3 py-2.5 text-[12px] text-ai">当前视频为 MOCK 演示，导出文件名带 _MOCK，仅用于联调。</div>
      )}

      <Button
        size="lg"
        className="w-full"
        icon={<Download className="size-4" />}
        loading={exp.isPending || exporting}
        disabled={!canExport}
        onClick={() => exp.mutate(undefined)}
      >
        {exporting ? "正在合成 1080×1920 成片…" : "导出 MP4 成片"}
      </Button>
      {!appearance && <p className="-mt-3 text-center text-[11px] text-muted">请先人工确认商品外观</p>}

      {job && (
        <div className="rounded-xl border border-line p-3">
          {job.status === "succeeded" && job.url ? (
            <>
              <video src={job.url} controls className="mx-auto aspect-[9/16] w-48 rounded-lg bg-ink" />
              <div className="mt-3 flex items-center justify-between text-[12px] text-muted">
                <span>
                  1080×1920 · {job.duration_sec?.toFixed(1)}s · H.264/AAC
                </span>
                <a className="font-medium text-ai hover:underline" href={api.downloadUrl(job.id)}>
                  下载成片
                </a>
              </div>
              {job.warnings.length > 0 && <p className="mt-2 text-[12px] text-warn">{job.warnings.join("；")}</p>}
            </>
          ) : job.status === "failed" ? (
            <p className="text-[12px] text-bad">导出失败：{job.error}</p>
          ) : (
            <p className="flex items-center gap-2 text-[12px] text-muted">
              <Spinner /> 正在烧录贴片、混音并编码…
            </p>
          )}
        </div>
      )}

      <CostPanel data={data} />
      <Button variant="ghost" size="sm" className="w-full" icon={<RefreshCw className="size-3.5" />} onClick={() => cl.refetch()}>
        重新检查
      </Button>
    </div>
  );
}
