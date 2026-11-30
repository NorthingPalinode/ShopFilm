import { useEffect, useState } from "react";
import clsx from "clsx";
import { AlertTriangle, ArrowRight, CheckCircle2, Clock, Gauge, RotateCcw, Video } from "lucide-react";
import { ProjectVideoMenu } from "../components/ProductionControls";
import { timeRange } from "../lib/production";
import { Badge, Button, Card, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { fmtSec, useProjectAction } from "../lib/hooks";
import { aspectCss } from "../lib/production";
import type { AspectRatio, ProjectState, Shot, Task } from "../lib/types";

const STATUS: Record<Task["status"], string> = { pending: "排队中", running: "生成中", succeeded: "已完成", failed: "失败" };

export function latestVideo(s: Shot): Task | undefined {
  return s.video_versions[s.video_versions.length - 1];
}

export function activeVideo(s: Shot): Task | undefined {
  return s.video_versions.find((v) => v.id === s.active_video_task_id);
}

export default function Step4Generate({ data, onNext }: { data: ProjectState; onNext: () => void }) {
  const id = data.project.id;
  const shots = data.shots;
  const done = shots.filter((s) => activeVideo(s) && !s.video_too_short).length;
  const pct = shots.length ? Math.round((done / shots.length) * 100) : 0;
  const genAll = useProjectAction(id, () => api.genVideos(id));
  const needStart = shots.some((s) => (!activeVideo(s) || s.video_too_short) && !["pending", "running"].includes(latestVideo(s)?.status ?? ""));

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
      <div>
        <Card className="mb-5 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <Video className="size-5 text-coffee" />
            <h2 className="studio-panel-title text-xl font-bold text-coffee">视频生成中心</h2>
            <span className="text-[13px] text-muted">
              {done}/{shots.length} 个镜头完成 · 刷新页面或关闭浏览器不会中断生成
            </span>
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <ProjectVideoMenu data={data} />
              {needStart && (
                <Button variant="ai" size="sm" loading={genAll.isPending} onClick={() => genAll.mutate(undefined)}>
                  生成视频
                </Button>
              )}
              <Button size="sm" icon={<ArrowRight className="size-3.5" />} disabled={done === 0} onClick={onNext}>
                预览与修改
              </Button>
            </div>
          </div>
          <div className="mt-4 h-2 overflow-hidden rounded-full bg-subtle">
            <div className="h-full rounded-full bg-gradient-to-r from-coffee to-coffee transition-all duration-700" style={{ width: `${pct}%` }} />
          </div>
          {data.project.production.status === "running" ?
            <p className="mt-2 text-sm text-muted">预计还需 {fmtSec(data.project.production.remaining_seconds)}</p> :
            needStart && <p className="mt-2 text-sm text-muted">预计 {timeRange(data.project.production.min_seconds, data.project.production.max_seconds)}</p>}
        </Card>

        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {shots.map((s) => (
            <GenCard key={s.id} shot={s} projectId={id} ratio={data.project.aspect_ratio} />
          ))}
        </div>
      </div>

      <GenerationSummary data={data} />
    </div>
  );
}

function GenCard({ shot, projectId, ratio }: { shot: Shot; projectId: string; ratio: AspectRatio }) {
  const t = latestVideo(shot);
  const active = activeVideo(shot);
  const busy = t && (t.status === "pending" || t.status === "running");
  const retry = useProjectAction(projectId, () => api.genVideo(shot.id));
  const retake = useProjectAction(projectId, (feedback: string) => api.regenVideo(shot.id, feedback, []));
  return (
    <Card className="overflow-hidden">
      <div className="relative bg-subtle" style={{ aspectRatio: aspectCss(ratio) }}>
        {active?.url && !busy ? (
          <video src={active.url} className="absolute inset-0 size-full object-contain" muted loop playsInline autoPlay />
        ) : (
          shot.keyframe_url && <img src={shot.keyframe_url} className={clsx("absolute inset-0 size-full object-contain", busy && "opacity-50 blur-[1px]")} alt="" />
        )}
        {busy && (
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="flex items-center gap-2 rounded-full bg-surface/90 px-3 py-1.5 text-sm text-coffee shadow">
              <Spinner /> {STATUS[t!.status]}…
              <Elapsed since={t!.created_at} />
            </span>
          </div>
        )}
        <div className="absolute left-2.5 top-2.5 flex gap-1">
          <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
          {t && t.version_no > 1 && <Badge className="bg-surface/90">v{t.version_no}</Badge>}
          {import.meta.env.DEV && active?.is_mock && <Badge tone="mock">MOCK</Badge>}
        </div>
      </div>
      <div className="space-y-2 p-3.5">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold text-coffee">{shot.title}</span>
          {t && (
            <Badge tone={t.status === "succeeded" ? "ok" : t.status === "failed" ? "bad" : "ai"}>
              {t.status === "succeeded" ? <CheckCircle2 className="size-3" /> : null}
              {STATUS[t.status]}
            </Badge>
          )}
        </div>
        {t?.elapsed_sec != null && (
          <div className="flex items-center gap-1 text-[12px] text-muted">
            <Clock className="size-3" /> 用时 {fmtSec(t.elapsed_sec)}
          </div>
        )}
        {t?.status === "succeeded" && <VideoQCBox task={t} retrying={retry.isPending} retaking={retake.isPending} onRetake={(note) => retake.mutate(note)} />}
        {shot.video_too_short && !busy && t?.status !== "failed" && (
          <Button size="sm" variant="outline" className="w-full" loading={retry.isPending} disabled={retake.isPending} icon={<RotateCcw className="size-3.5" />} onClick={() => retry.mutate(undefined)}>
            按新配音重拍
          </Button>
        )}
        {t?.status === "failed" && (
          <>
            <p className="line-clamp-3 text-[12px] text-danger">{t.error}</p>
            <Button size="sm" variant="outline" className="w-full" loading={retry.isPending} icon={<RotateCcw className="size-3.5" />} onClick={() => retry.mutate(undefined)}>
              只重试这个镜头
            </Button>
          </>
        )}
        {!t && (
          <Button size="sm" variant="outline" className="w-full" loading={retry.isPending} onClick={() => retry.mutate(undefined)}>
            生成这个镜头
          </Button>
        )}
        {shot.video_stale && (
          <p className="flex items-center gap-1 text-[12px] text-warning">
            <AlertTriangle className="size-3" /> 首帧已更换，视频已过期
          </p>
        )}
      </div>
    </Card>
  );
}

/** AI check of the finished clip: product consistency vs. the photo, artifacts, and whether the move happened. */
function VideoQCBox({ task, retrying, retaking, onRetake }: { task: Task; retrying: boolean; retaking: boolean; onRetake: (note: string) => void }) {
  if (task.is_mock) return null;
  if (task.qc_status === "running") {
    return (
      <p className="flex items-center gap-1.5 text-[12px] text-coffee">
        <Spinner className="size-3" /> AI 正在检查这段视频…
      </p>
    );
  }
  const q = task.qc;
  if (!q) return null;
  return (
    <div className={clsx("rounded-xl px-2.5 py-2 text-[12px]", q.passed ? "bg-success/10" : "bg-warning/10")}>
      <div className="flex items-center gap-1.5 font-medium">
        {q.passed ? <CheckCircle2 className="size-3.5 text-success" /> : <AlertTriangle className="size-3.5 text-warning" />}
        <span className={q.passed ? "text-success" : "text-warning"}>视频质检 {q.total} 分{q.passed ? "" : " · 建议重拍"}</span>
      </div>
      <p className="mt-1 leading-relaxed text-secondary">{q.summary}</p>
      {!q.passed && q.issues.length > 0 && (
        <ul className="mt-1 list-disc pl-4 text-muted">
          {q.issues.slice(0, 3).map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      )}
      {!q.passed && (
        <Button size="sm" variant="outline" className="mt-2 w-full" loading={retaking} disabled={retrying} icon={<RotateCcw className="size-3.5" />} onClick={() => onRetake(q.fix || "修正质检指出的问题")}>
          按质检意见重拍
        </Button>
      )}
    </div>
  );
}

export function GenerationSummary({ data }: { data: ProjectState }) {
  const s = data.stats;
  const n = data.shots.length || 1;
  return (
    <Card className="h-fit p-5">
      <h3 className="flex items-center gap-2 font-semibold text-coffee">
        <Gauge className="size-4 text-coffee" /> 生成记录
      </h3>
      <p className="mt-1 text-[12px] text-muted">先审首帧再拍视频，只重拍不满意的镜头。</p>
      <dl className="mt-4 space-y-3 text-sm">
        <Stat k="视频生成调用" v={`${s.video_generations} 次`} sub={`${n} 个镜头，平均每镜 ${(s.video_generations / n).toFixed(1)} 次`} />
        <Stat k="首帧生图调用" v={`${s.keyframe_generations} 次`} sub="静态图审核" />
        <Stat k="累计生成耗时" v={fmtSec(s.generation_seconds)} />
        <Stat k="失败任务" v={`${s.failed} 个`} sub="失败的镜头可单独重试，不影响其他镜头" />
      </dl>
    </Card>
  );
}

function Stat({ k, v, sub }: { k: string; v: string; sub?: string }) {
  return (
    <div className="rounded-xl bg-canvas px-3.5 py-2.5">
      <div className="flex items-baseline justify-between">
        <dt className="text-[12px] text-muted">{k}</dt>
        <dd className="font-semibold tabular-nums text-coffee">{v}</dd>
      </div>
      {sub && <div className="mt-0.5 text-[11px] text-muted">{sub}</div>}
    </div>
  );
}

function Elapsed({ since }: { since: string | null }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  if (!since) return null;
  const sec = Math.max(0, Math.round((now - new Date(since).getTime()) / 1000));
  return <span className="text-[12px] tabular-nums text-muted">{sec} 秒</span>;
}
