import clsx from "clsx";
import { AlertTriangle, ArrowRight, CheckCircle2, Clock, Gauge, RotateCcw, Video } from "lucide-react";
import { Badge, Button, Card, Spinner, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";
import { fmtSec, useProjectAction } from "../lib/hooks";
import type { ProjectState, Shot, Task } from "../lib/types";
import { useQueryClient } from "@tanstack/react-query";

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
  const done = shots.filter((s) => activeVideo(s)).length;
  const pct = shots.length ? Math.round((done / shots.length) * 100) : 0;
  const genAll = useProjectAction(id, () => api.genVideos(id));
  const needStart = shots.some((s) => !activeVideo(s) && !["pending", "running"].includes(latestVideo(s)?.status ?? ""));

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
      <div>
        <Card className="mb-5 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <Video className="size-5 text-ai" />
            <h2 className="text-lg font-semibold text-brew">视频生成中心</h2>
            <span className="text-[13px] text-muted">
              {done}/{shots.length} 个镜头完成 · 刷新页面或关闭浏览器不会中断生成
            </span>
            <div className="ml-auto flex gap-2">
              {needStart && (
                <Button variant="ai" size="sm" loading={genAll.isPending} onClick={() => genAll.mutate(undefined)}>
                  生成未完成的镜头
                </Button>
              )}
              <Button size="sm" icon={<ArrowRight className="size-3.5" />} disabled={done === 0} onClick={onNext}>
                预览与修改
              </Button>
            </div>
          </div>
          <div className="mt-4 h-2 overflow-hidden rounded-full bg-oat">
            <div className="h-full rounded-full bg-gradient-to-r from-caramel to-ai transition-all duration-700" style={{ width: `${pct}%` }} />
          </div>
        </Card>

        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
          {shots.map((s) => (
            <GenCard key={s.id} shot={s} projectId={id} />
          ))}
        </div>
      </div>

      <CostPanel data={data} />
    </div>
  );
}

function GenCard({ shot, projectId }: { shot: Shot; projectId: string }) {
  const qc = useQueryClient();
  const t = latestVideo(shot);
  const active = activeVideo(shot);
  const busy = t && (t.status === "pending" || t.status === "running");
  const retry = async () => {
    try {
      await api.genVideo(shot.id);
      qc.invalidateQueries({ queryKey: ["project", projectId] });
    } catch (e) {
      toast(errMsg(e));
    }
  };
  return (
    <Card className="overflow-hidden">
      <div className="relative aspect-[9/16] bg-oat">
        {active?.url && !busy ? (
          <video src={active.url} className="size-full object-cover" muted loop playsInline autoPlay />
        ) : (
          shot.keyframe_url && <img src={shot.keyframe_url} className={clsx("size-full object-cover", busy && "opacity-50 blur-[1px]")} alt="" />
        )}
        {busy && (
          <div className="absolute inset-0 flex items-center justify-center">
            <span className="flex items-center gap-2 rounded-full bg-white/90 px-3 py-1.5 text-sm text-ai shadow">
              <Spinner /> {STATUS[t!.status]}…
            </span>
          </div>
        )}
        <div className="absolute left-2.5 top-2.5 flex gap-1">
          <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
          {t && t.version_no > 1 && <Badge className="bg-white/90">v{t.version_no}</Badge>}
          {active?.is_mock && <Badge tone="mock">MOCK</Badge>}
        </div>
      </div>
      <div className="space-y-2 p-3.5">
        <div className="flex items-center justify-between">
          <span className="text-sm font-semibold text-brew">{shot.title}</span>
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
        {t?.status === "failed" && (
          <>
            <p className="line-clamp-3 text-[12px] text-bad">{t.error}</p>
            <Button size="sm" variant="outline" className="w-full" icon={<RotateCcw className="size-3.5" />} onClick={retry}>
              只重试这个镜头
            </Button>
          </>
        )}
        {!t && (
          <Button size="sm" variant="outline" className="w-full" onClick={retry}>
            生成这个镜头
          </Button>
        )}
        {shot.video_stale && (
          <p className="flex items-center gap-1 text-[12px] text-warn">
            <AlertTriangle className="size-3" /> 首帧已更换，视频已过期
          </p>
        )}
      </div>
    </Card>
  );
}

export function CostPanel({ data }: { data: ProjectState }) {
  const s = data.stats;
  const n = data.shots.length || 1;
  return (
    <Card className="h-fit p-5">
      <h3 className="flex items-center gap-2 font-semibold text-brew">
        <Gauge className="size-4 text-caramel" /> 降本面板
      </h3>
      <p className="mt-1 text-[12px] text-muted">先审首帧再拍视频，只重拍不满意的镜头。</p>
      <dl className="mt-4 space-y-3 text-sm">
        <Stat k="视频生成调用" v={`${s.video_generations} 次`} sub={`${n} 个镜头，平均每镜 ${(s.video_generations / n).toFixed(1)} 次`} />
        <Stat k="首帧生图调用" v={`${s.keyframe_generations} 次`} sub="静态图审核，成本远低于视频" />
        <Stat k="累计生成耗时" v={fmtSec(s.generation_seconds)} />
        <Stat k="失败任务" v={`${s.failed} 个`} sub="失败的镜头可单独重试，不影响其他镜头" />
      </dl>
    </Card>
  );
}

function Stat({ k, v, sub }: { k: string; v: string; sub?: string }) {
  return (
    <div className="rounded-xl bg-cream px-3.5 py-2.5">
      <div className="flex items-baseline justify-between">
        <dt className="text-[12px] text-muted">{k}</dt>
        <dd className="font-semibold tabular-nums text-brew">{v}</dd>
      </div>
      {sub && <div className="mt-0.5 text-[11px] text-muted">{sub}</div>}
    </div>
  );
}
