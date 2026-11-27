import clsx from "clsx";
import { AlertTriangle, ArrowRight, Camera, Check, ChevronDown, ImageIcon, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, Counter, Spinner, errMsg, inputCls, toast } from "../components/ui";
import { api } from "../lib/api";
import { useDebounced, useProjectAction } from "../lib/hooks";
import type { ProjectState, Shot } from "../lib/types";
import { useQueryClient } from "@tanstack/react-query";

export const SHOT_TYPE: Record<Shot["shot_type"], string> = {
  process: "过程镜头",
  hero: "成品镜头 · 参考原图",
  outro: "收尾镜头 · 价格卡",
};

export default function Step3Storyboard({ data, onNext }: { data: ProjectState; onNext: () => void }) {
  const id = data.project.id;
  const shots = data.shots;
  const genAll = useProjectAction(id, () => api.genKeyframes(id, true));
  const approveAll = useProjectAction(id, async () => {
    for (const s of shots) if (s.keyframe_url && !s.keyframe_approved) await api.approveKeyframe(s.id, true);
  });
  const regenBoard = useProjectAction(id, () => api.genStoryboard(id));
  const startVideos = useProjectAction(id, () => api.genVideos(id));

  const missing = shots.filter((s) => !s.keyframe_url && s.keyframe_task?.status !== "pending" && s.keyframe_task?.status !== "running");
  const generating = shots.some((s) => s.keyframe_task && ["pending", "running"].includes(s.keyframe_task.status));
  const allApproved = shots.length > 0 && shots.every((s) => s.keyframe_url && s.keyframe_approved);
  const total = data.total_duration;
  const durOk = total >= 15 && total <= 30;
  const hasVideos = shots.some((s) => s.video_versions.length);

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div>
          <h2 className="text-lg font-semibold text-brew">分镜与首帧审核</h2>
          <p className="text-[13px] text-muted">先看静态首帧，满意了再拍视频——不满意的只重画那一张，几秒钟、几乎不花钱。</p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Badge tone={durOk ? "ok" : "bad"} className="h-7 px-3 text-[12px]">
            总时长 {total}s {durOk ? "· 符合 15–30s" : "· 需在 15–30s 之间"}
          </Badge>
          <Button
            variant="ghost"
            size="sm"
            icon={<RefreshCw className="size-3.5" />}
            loading={regenBoard.isPending}
            onClick={() => {
              if (window.confirm("重新拆分镜会替换当前所有镜头（包括已生成的首帧和视频），确定吗？")) regenBoard.mutate(undefined);
            }}
          >
            重新拆分镜
          </Button>
          {missing.length > 0 && (
            <Button variant="ai" size="sm" icon={<Sparkles className="size-3.5" />} loading={genAll.isPending} onClick={() => genAll.mutate(undefined)}>
              生成{missing.length === shots.length ? "全部" : "缺少的"}首帧
            </Button>
          )}
          {!allApproved && shots.some((s) => s.keyframe_url) && (
            <Button variant="outline" size="sm" icon={<Check className="size-3.5" />} loading={approveAll.isPending} onClick={() => approveAll.mutate(undefined)}>
              全部通过
            </Button>
          )}
          {hasVideos ? (
            <Button size="sm" icon={<ArrowRight className="size-3.5" />} onClick={onNext}>
              去视频生成
            </Button>
          ) : (
            <Button
              size="sm"
              icon={<ArrowRight className="size-3.5" />}
              disabled={!allApproved || !durOk || generating}
              loading={startVideos.isPending}
              onClick={() => startVideos.mutate(undefined, { onSuccess: onNext })}
              title={!allApproved ? "每个镜头的首帧都通过审核后才能开始" : ""}
            >
              开始生成视频
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
        {shots.map((s) => (
          <ShotCard key={s.id} shot={s} projectId={id} />
        ))}
      </div>
    </div>
  );
}

type Draft = Pick<Shot, "duration_sec" | "visual_description_zh" | "narration_text" | "subtitle_text" | "overlay_badge_text">;

export function useShotDraft(shot: Shot, projectId: string) {
  const qc = useQueryClient();
  const pick = (s: Shot): Draft => ({
    duration_sec: s.duration_sec,
    visual_description_zh: s.visual_description_zh,
    narration_text: s.narration_text,
    subtitle_text: s.subtitle_text,
    overlay_badge_text: s.overlay_badge_text,
  });
  const [draft, setDraft] = useState<Draft>(pick(shot));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => setDraft(pick(shot)), [shot.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = useDebounced(async (d: Draft) => {
    setSaving(true);
    try {
      await api.patchShot(shot.id, d);
      setError(null);
      qc.invalidateQueries({ queryKey: ["project", projectId] });
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setSaving(false);
    }
  }, 600);

  const update = (patch: Partial<Draft>) => {
    const next = { ...draft, ...patch };
    setDraft(next);
    save(next);
  };
  return { draft, update, error, saving };
}

function ShotCard({ shot, projectId }: { shot: Shot; projectId: string }) {
  const qc = useQueryClient();
  const { draft, update, error, saving } = useShotDraft(shot, projectId);
  const [showPrompt, setShowPrompt] = useState(false);
  const kt = shot.keyframe_task;
  const busy = kt && (kt.status === "pending" || kt.status === "running");
  const refresh = () => qc.invalidateQueries({ queryKey: ["project", projectId] });

  const regen = async () => {
    try {
      await api.regenKeyframe(shot.id);
      refresh();
    } catch (e) {
      toast(errMsg(e));
    }
  };
  const approve = async (v: boolean) => {
    try {
      await api.approveKeyframe(shot.id, v);
      refresh();
    } catch (e) {
      toast(errMsg(e));
    }
  };

  return (
    <Card className={clsx("flex flex-col overflow-hidden", shot.keyframe_approved && "ring-1 ring-ok/40")}>
      <div className="relative aspect-[9/16] max-h-[420px] bg-oat">
        {shot.keyframe_url && <img src={shot.keyframe_url} className={clsx("size-full object-cover transition", busy && "opacity-40")} alt="" />}
        {busy && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-sm text-ai">
            {!shot.keyframe_url && <div className="skeleton absolute inset-0" />}
            <span className="relative flex items-center gap-2 rounded-full bg-white/90 px-3 py-1.5 shadow">
              <Spinner /> 正在画首帧…
            </span>
          </div>
        )}
        {!shot.keyframe_url && !busy && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-muted">
            <ImageIcon className="size-8" />
            {kt?.status === "failed" && <span className="px-4 text-center text-[12px] text-bad">失败：{kt.error}</span>}
            <Button size="sm" variant="ai" onClick={regen}>
              生成首帧
            </Button>
          </div>
        )}
        <div className="absolute left-2.5 top-2.5 flex flex-wrap gap-1">
          <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
          <Badge className="bg-white/90">{SHOT_TYPE[shot.shot_type]}</Badge>
        </div>
        <div className="absolute right-2.5 top-2.5 flex flex-col items-end gap-1">
          {shot.keyframe_approved && (
            <Badge tone="ok" className="bg-white">
              <Check className="size-3" /> 已通过
            </Badge>
          )}
          {shot.keyframe_stale && (
            <Badge tone="warn" className="bg-white">
              <AlertTriangle className="size-3" /> 首帧已过期
            </Badge>
          )}
        </div>
        {shot.ref_url && (
          <img
            src={shot.ref_url}
            title="参考的商品原图"
            className="absolute bottom-2.5 left-2.5 size-12 rounded-lg border-2 border-white object-cover shadow"
            alt=""
          />
        )}
      </div>

      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-semibold text-brew">{shot.title}</h3>
          <select
            className="rounded-lg border border-line bg-cream px-1.5 py-0.5 text-[12px] text-brew"
            value={draft.duration_sec}
            onChange={(e) => update({ duration_sec: Number(e.target.value) })}
          >
            {[3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n} 秒
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-1.5 text-[12px] text-muted">
          <Camera className="size-3" /> {shot.camera_scale} · {shot.camera_movement}
        </div>
        <textarea
          className={clsx(inputCls, "min-h-16 resize-none text-[13px]")}
          value={draft.visual_description_zh}
          onChange={(e) => update({ visual_description_zh: e.target.value })}
        />
        <p className="rounded-lg bg-cream px-3 py-2 text-[12px] leading-relaxed text-brew-soft">
          <span className="font-medium">为什么这样拍：</span>
          {shot.director_intent_zh}
        </p>
        {(shot.photo_elements_zh || shot.ai_elements_zh) && (
          <div className="space-y-1 text-[12px]">
            {shot.photo_elements_zh && (
              <div className="flex gap-1.5 text-ok">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0" />
                <span>来自你的照片：{shot.photo_elements_zh}</span>
              </div>
            )}
            {shot.ai_elements_zh && (
              <div className="flex gap-1.5 text-ai">
                <Sparkles className="mt-0.5 size-3.5 shrink-0" />
                <span>{shot.ai_elements_zh}</span>
              </div>
            )}
          </div>
        )}
        <TextRow label="口播" value={draft.narration_text} limit={charLimit(draft.duration_sec)} onChange={(v) => update({ narration_text: v })} />
        <TextRow label="字幕" value={draft.subtitle_text} limit={charLimit(draft.duration_sec)} onChange={(v) => update({ subtitle_text: v })} />
        <TextRow label="贴片" value={draft.overlay_badge_text} limit={10} onChange={(v) => update({ overlay_badge_text: v })} placeholder="可选，如 ¥22" />
        {error && <p className="text-[12px] text-bad">{error}</p>}
        {saving && <p className="text-[11px] text-muted">保存中…</p>}

        <button className="flex items-center gap-1 text-[12px] text-muted hover:text-brew" onClick={() => setShowPrompt((v) => !v)}>
          <ChevronDown className={clsx("size-3.5 transition", showPrompt && "rotate-180")} /> 查看专业提示词
        </button>
        {showPrompt && (
          <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-cream p-2.5 text-[11px] leading-relaxed text-brew-soft">
            {kt?.prompt_used || shot.keyframe_prompt}
          </pre>
        )}

        <div className="mt-auto flex gap-2 pt-1">
          <Button variant="outline" size="sm" className="flex-1" icon={<RefreshCw className="size-3.5" />} disabled={!!busy} onClick={regen}>
            重绘首帧
          </Button>
          {shot.keyframe_approved ? (
            <Button variant="ghost" size="sm" className="flex-1" onClick={() => approve(false)}>
              撤销通过
            </Button>
          ) : (
            <Button size="sm" className="flex-1" icon={<Check className="size-3.5" />} disabled={!shot.keyframe_url || !!busy} onClick={() => approve(true)}>
              通过
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

export function TextRow({
  label,
  value,
  limit,
  onChange,
  placeholder,
}: {
  label: string;
  value: string;
  limit: number;
  onChange: (v: string) => void;
  placeholder?: string;
}) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-8 shrink-0 text-[12px] text-muted">{label}</span>
      <input className={clsx(inputCls, "h-8 py-1 text-[13px]")} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      <Counter value={value} limit={limit} />
    </div>
  );
}

export const charLimit = (sec: number) => Math.max(4, Math.floor(4 * (sec - 0.5)));
