import { aspectCss, filmDuration, shotDescription, timeRange } from "../lib/production";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  BookOpenText,
  ImageIcon,
  Mic,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { JournalList } from "../components/DirectorJournal";
import { ProfileMenu, ProjectVideoMenu, ProjectVoiceMenu, ShotCountMenu } from "../components/ProductionControls";
import { Badge, Button, Card, Counter, Modal, Spinner, errMsg, inputCls, toast } from "../components/ui";
import { api } from "../lib/api";
import { useDebounced, useProjectAction } from "../lib/hooks";
import type { AspectRatio, ProjectState, Shot } from "../lib/types";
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
  const regenBoard = useProjectAction(id, (count?: number) => api.genStoryboard(id, count));
  const addShot = useProjectAction(id, () => api.addShot(id), { success: "已新增 1 个镜头，可直接编辑并生成首帧" });
  const removeShot = useProjectAction(id, (sid: string) => api.deleteShot(sid), { success: "已删除该镜头" });
  const startVideos = useProjectAction(id, () => api.genVideos(id));

  const missing = shots.filter((s) => !s.keyframe_url && s.keyframe_task?.status !== "pending" && s.keyframe_task?.status !== "running");
  const generating = shots.some((s) => s.keyframe_task && ["pending", "running"].includes(s.keyframe_task.status));
  const allApproved = shots.length > 0 && shots.every((s) => s.keyframe_url && s.keyframe_approved);
  const total = data.total_duration;
  const finalDuration = total + data.end_card_seconds;
  const durOk = finalDuration >= 15 && finalDuration <= 30;
  const hasVideos = shots.some((s) => s.video_versions.length);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const voice = useNarrationAction(id);
  const soundOnly = data.project.sound_only;
  const voiceStale = !soundOnly && shots.some((s) => s.narration_text && (!s.voice_timed || !s.tts_url || s.tts_stale));

  // Auto-continue: a fresh storyboard starts drawing keyframes immediately (cheap, a few seconds each).
  const autoKf = useRef(false);
  useEffect(() => {
    if (!autoKf.current && !voiceStale && shots.length && shots.every((s) => !s.keyframe_url && !s.keyframe_task) && !data.project.autopilot?.running) {
      autoKf.current = true;
      genAll.mutate(undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shots.length, voiceStale]);

  return (
    <div>
      <h2 className="studio-panel-title mb-4 text-2xl font-extrabold">分镜与首帧审核</h2>
      <div className="mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-border-warm bg-accent-soft/55 p-3 text-sm">
        <b className="flex items-center gap-1.5"><ShieldCheck className="size-4 text-success" />{data.brief.is_locked ? "商品事实已锁定" : "商品事实待确认"}</b>
        {[data.brief.name, data.brief.price_text, data.brief.promo_text].filter(Boolean).map((text, i) => <span className="border-l border-strong pl-3 text-secondary" key={i}>{text}</span>)}
      </div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {soundOnly ? <Badge tone="neutral">纯音效版 · {finalDuration || data.project.production.duration} 秒</Badge> : <ShotCountMenu count={shots.length || data.project.target_shot_count} duration={shots.length && !voiceStale ? Number(finalDuration.toFixed(1)) : undefined} durations={data.project.production.duration_options} choose={(target) => {
            if (target !== shots.length && !regenBoard.isPending && window.confirm("重新拆分镜会替换现有首帧和视频，确定吗？")) regenBoard.mutate(target);
          }} />}
          <Button variant="outline" size="sm" icon={<Plus className="size-3.5" />} loading={addShot.isPending} disabled={shots.length >= 8} onClick={() => addShot.mutate(undefined)}>加一镜</Button>
          <Button variant="ghost" size="sm" icon={<RefreshCw className="size-3.5" />} loading={regenBoard.isPending} onClick={() => {
            if (window.confirm("重新拆分镜会替换现有首帧和视频，确定吗？")) regenBoard.mutate(shots.length || 4);
          }}>重拆</Button>
          {data.end_card_seconds > 0 && !voiceStale && <Badge tone={durOk ? "neutral" : "bad"}>预计约 {Math.round(finalDuration)} 秒 · 含门店卡</Badge>}
          {!durOk && !voiceStale && <Badge tone="bad">总时长需 15–30 秒</Badge>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ProfileMenu slot="image" />
          <Button icon={<Sparkles className="size-4" />} loading={genAll.isPending || generating} disabled={!missing.length} onClick={() => genAll.mutate(undefined)}>生成首帧</Button>
        </div>
      </div>
      {!soundOnly && <div className="mb-4 flex flex-wrap items-center gap-2">
        {shots.length > 0 && <span className="text-sm text-muted">每幕口播建议约 {data.narration_target} 字，配音后确定画面时长</span>}
        {voiceStale && <span className="inline-flex items-center gap-1 text-sm text-warning"><Mic className="size-4" />口播待配音或有改动</span>}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <ProjectVoiceMenu data={data} />
          <Button size="sm" variant="outline" loading={voice.isPending && !voice.variables} disabled={!shots.length || voice.isPending} onClick={() => voice.mutate(false)}>重新配音</Button>
          <Button size="sm" variant="outline" loading={voice.isPending && !!voice.variables} disabled={!shots.length || voice.isPending} onClick={() => voice.mutate(true)}>扩充口播并配音</Button>
        </div>
      </div>}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {shots.map((s) => (
          <ShotCard
            key={s.id}
            shot={s}
            ratio={data.project.aspect_ratio}
            soundOnly={soundOnly}
            projectId={id}
            chips={data.edit_chips}
            canDelete={shots.length > 1}
            deleting={removeShot.isPending && removeShot.variables === s.id}
            onDelete={() => {
              const hasMedia = !!s.keyframe_url || s.video_versions.length > 0;
              if (!hasMedia || window.confirm(`确定删除「镜头 ${s.order_index + 1} · ${s.title}」？`)) {
                removeShot.mutate(s.id);
              }
            }}
          />
        ))}
      </div>
      <Card className="mt-5 flex flex-wrap items-center gap-4 p-4">
        <div className="min-w-0 flex-1">
          <h3 className="flex items-center gap-2 font-semibold"><BookOpenText className="size-4" /> 导演手记</h3>
          <p className="mt-1 text-sm text-secondary">{data.project.journal.filter((entry) => entry.step <= 3).at(-1)?.text ?? "审核首帧后，导演会按分镜逐一拍摄。"}</p>
        </div>
        <Button icon={<ArrowRight className="size-4" />} loading={approveAll.isPending || startVideos.isPending} disabled={!shots.length || shots.some((shot) => !shot.keyframe_url) || (!durOk && !voiceStale) || generating || voice.isPending} onClick={() => {
          const next = () => hasVideos ? onNext() : setConfirmOpen(true);
          if (allApproved) next();
          else approveAll.mutate(undefined, { onSuccess: next });
        }}>全部通过并继续</Button>
        {data.project.journal.length > 1 && <details className="w-full text-sm text-secondary">
          <summary className="mb-2">查看完整手记</summary>
          <JournalList entries={data.project.journal} compact />
        </details>}
      </Card>

      <Modal open={confirmOpen} onClose={() => setConfirmOpen(false)} title="开拍前确认">
        <ConfirmSummary data={data} />
        <div className="mt-4"><ProjectVideoMenu data={data} /></div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmOpen(false)}>
            再看看
          </Button>
          <Button
            icon={<ArrowRight className="size-4" />}
            loading={startVideos.isPending}
            onClick={() => startVideos.mutate(undefined, { onSuccess: () => (setConfirmOpen(false), onNext()) })}
          >
            确认，开始生成 {shots.length} 个视频镜头
          </Button>
        </div>
      </Modal>
    </div>
  );
}

function ConfirmSummary({ data }: { data: ProjectState }) {
  const n = data.shots.length;
  const soundOnly = data.project.sound_only;
  const rows: [string, string][] = [
    ["镜头", `${n} 个 · ${soundOnly || data.shots.every((s) => s.voice_timed && !s.tts_stale) ? filmDuration(data.total_duration + data.end_card_seconds, data.end_card_seconds > 0, data.project.aspect_ratio) : `每幕约 ${data.narration_target} 字`}`],
    ["视频模型", import.meta.env.DEV || !data.providers.video.is_mock ? data.project.production.model : "视频拍摄"],
    ["预计耗时", "约 " + timeRange(data.project.production.min_seconds, data.project.production.max_seconds)],
    ["声音", soundOnly ? "音效与背景音乐" : "配音与背景音乐，画面按口播长短安排"],
  ];
  return (
    <div>
      <dl className="divide-y divide-border-warm rounded-xl border border-border-warm">
        {rows.map(([k, val]) => (
          <div key={k} className="flex gap-3 px-4 py-2.5 text-[13px]">
            <dt className="w-20 shrink-0 text-muted">{k}</dt>
            <dd className="text-coffee">{val}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-3 grid grid-cols-4 gap-2">
        {data.shots.map((s) => (
          <div key={s.id} className="overflow-hidden rounded-lg border border-border-warm">
            {s.keyframe_url && <img src={s.keyframe_url} className="w-full object-cover" style={{ aspectRatio: aspectCss(data.project.aspect_ratio) }} alt="" />}
            <div className="truncate px-1.5 py-1 text-[11px] text-muted">
              {s.order_index + 1}. {s.title} {(soundOnly || s.voice_timed && !s.tts_stale) ? `· ${s.duration_sec.toFixed(1)} 秒` : ""}
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-[12px] text-muted">生成过程中可以离开页面，结果会自动保存；不满意的镜头之后可以单独重拍。</p>
    </div>
  );
}

export function useNarrationAction(projectId: string) {
  return useProjectAction(projectId, async (expand: boolean) => {
    const result = await api.prepareVoice(projectId, expand);
    const { expanded, retake, total_duration } = result.voice;
    const summary = expanded.length ? `已扩充 ${expanded.length} 幕口播` : expand ? "已试配，现有口播字数足够" : "已按现有口播重新配音";
    toast(`${summary}，成片约 ${total_duration.toFixed(1)} 秒${retake.length ? `。镜头 ${retake.join("、")} 需要重新生成` : ""}`, "info");
    return result;
  });
}

type Draft = Pick<Shot, "visual_description_zh" | "narration_text" | "subtitle_text" | "overlay_badge_text">;
type DraftState = { pending: Partial<Draft>; inFlight: Partial<Draft> | null; error: string | null };

function createDraftStore() {
  let state: DraftState = { pending: {}, inFlight: null, error: null };
  const listeners = new Set<() => void>();
  return {
    get: () => state,
    set: (next: DraftState) => {
      state = next;
      for (const listener of listeners) listener();
    },
    subscribe: (listener: () => void) => {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    flushRequested: false,
  };
}

const unsavedDrafts = new Map<string, ReturnType<typeof createDraftStore>>();

export function useShotDraft(shot: Shot, projectId: string) {
  const qc = useQueryClient();
  const [store] = useState(() => unsavedDrafts.get(shot.id) ?? createDraftStore());
  const state = useSyncExternalStore(store.subscribe, store.get);
  const draft: Draft = {
    visual_description_zh: shot.visual_description_zh,
    narration_text: shot.narration_text,
    subtitle_text: shot.subtitle_text,
    overlay_badge_text: shot.overlay_badge_text,
    ...state.inFlight,
    ...state.pending,
  };

  const save = async () => {
    const current = store.get();
    if (current.inFlight) {
      store.flushRequested = true;
      return;
    }
    const patch = current.pending;
    if (!Object.keys(patch).length) return;
    const queryKey = ["project", projectId];
    store.set({ pending: {}, inFlight: patch, error: null });
    try {
      await qc.cancelQueries({ queryKey, exact: true });
      await api.patchShot(shot.id, patch);
      qc.setQueryData<ProjectState>(queryKey, (previous) => previous && ({
        ...previous,
        shots: previous.shots.map((item) => item.id === shot.id ? { ...item, ...patch } : item),
      }));
      await qc.invalidateQueries({ queryKey, exact: true });
      const pending = store.get().pending;
      store.set({ pending, inFlight: null, error: null });
      if (!Object.keys(pending).length) unsavedDrafts.delete(shot.id);
    } catch (e) {
      store.set({ pending: { ...patch, ...store.get().pending }, inFlight: null, error: errMsg(e) });
    }
    if (store.flushRequested) {
      store.flushRequested = false;
      void save();
    }
  };
  const debounced = useDebounced(save, 600, true);

  const update = (patch: Partial<Draft>) => {
    unsavedDrafts.set(shot.id, store);
    const current = store.get();
    store.set({ ...current, pending: { ...current.pending, ...patch }, error: null });
    debounced.schedule();
  };
  const retry = () => {
    debounced.cancel();
    void save();
  };
  return { draft, update, retry, error: state.error, saving: !!state.inFlight };
}

function ShotCard({
  shot,
  ratio,
  soundOnly,
  projectId,
  chips,
  canDelete,
  deleting,
  onDelete,
}: {
  shot: Shot;
  ratio: AspectRatio;
  soundOnly: boolean;
  projectId: string;
  chips: string[];
  canDelete: boolean;
  deleting: boolean;
  onDelete: () => void;
}) {
  const qc = useQueryClient();
  const { draft, update, retry, error, saving } = useShotDraft(shot, projectId);
  const kt = shot.keyframe_task;
  const busy = kt && (kt.status === "pending" || kt.status === "running");
  const textRejected = kt?.status === "failed" && kt.error_code === "InputTextSensitiveContentDetected";
  const canRecompose = textRejected && Boolean(shot.ref_url);
  const refresh = () => qc.invalidateQueries({ queryKey: ["project", projectId] });

  const [fbOpen, setFbOpen] = useState(false);
  const [fb, setFb] = useState("");
  const [fbChips, setFbChips] = useState<string[]>([]);
  const [regenLoading, setRegenLoading] = useState(false);
  const regen = async () => {
    setRegenLoading(true);
    try {
      await api.regenKeyframe(shot.id, fb.trim(), fbChips);
      setFbOpen(false);
      setFb("");
      setFbChips([]);
      refresh();
    } catch (e) {
      toast(errMsg(e));
    } finally {
      setRegenLoading(false);
    }
  };
  const regenPlain = async (compositionOnly = false) => {
    setRegenLoading(true);
    try {
      await api.regenKeyframe(shot.id, "", [], compositionOnly);
      await refresh();
    } catch (e) {
      toast(errMsg(e));
    } finally {
      setRegenLoading(false);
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
    <Card className={clsx("flex flex-col overflow-hidden", shot.keyframe_approved && "ring-1 ring-success/40")}>
      <div className="relative max-h-[290px] bg-subtle" style={{ aspectRatio: aspectCss(ratio) }}>
        {shot.keyframe_url && <img src={shot.keyframe_url} className={clsx("absolute inset-0 size-full object-contain transition", busy && "opacity-40")} alt="" />}
        {busy && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-sm text-coffee">
            {!shot.keyframe_url && <div className="skeleton absolute inset-0" />}
            <span className="relative flex items-center gap-2 rounded-full bg-surface/90 px-3 py-1.5 shadow">
              <Spinner /> 正在画首帧…
            </span>
          </div>
        )}
        {!shot.keyframe_url && !busy && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-muted">
            <ImageIcon className="size-8" />
            {!textRejected && <Button size="sm" variant="ai" loading={regenLoading} onClick={() => void regenPlain()}>
              生成首帧
            </Button>}
          </div>
        )}
        <div className="absolute left-2.5 top-2.5 flex flex-wrap gap-1">
          <Badge tone="brew">镜头 {shot.order_index + 1}</Badge>
          <Badge className="bg-surface/90">{SHOT_TYPE[shot.shot_type]}</Badge>
        </div>
        <div className="absolute right-2.5 top-2.5 flex flex-col items-end gap-1">
          {shot.keyframe_approved && (
            <Badge tone="ok" className="bg-surface">
              <Check className="size-3" /> 已通过
            </Badge>
          )}
          {!shot.keyframe_approved && shot.keyframe_url && <Badge tone="warn">待审核</Badge>}
          {shot.keyframe_stale && (
            <Badge tone="warn" className="bg-surface">
              <AlertTriangle className="size-3" /> 首帧已过期
            </Badge>
          )}
        </div>
        <button
          onClick={async () => {
            try {
              await api.patchShot(shot.id, { ref_mode: shot.ref_mode === "product" ? "none" : "product" });
              refresh();
            } catch (e) {
              toast(errMsg(e));
            }
          }}
          title={shot.ref_url ? "本镜锁定你的商品照片（点击改为 AI 自由生成）" : "本镜不参考商品照片（点击改为锁定照片）"}
          className="absolute bottom-2.5 left-2.5 flex items-center gap-1.5 rounded-lg bg-surface/90 p-1 pr-2 text-[11px] text-coffee shadow hover:bg-surface"
        >
          {shot.ref_url ? (
            <img src={shot.ref_url} className="size-9 rounded-md object-cover" alt="" />
          ) : (
            <span className="flex size-9 items-center justify-center rounded-md bg-accent-soft text-coffee">AI</span>
          )}
          {shot.ref_url ? "锁定原图" : "不参考照片"}
        </button>
      </div>

      <div className="flex flex-1 flex-col gap-2.5 p-3.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="min-w-0 truncate font-semibold text-coffee">{shot.title}</h3>
          <div className="flex shrink-0 items-center gap-1.5">
            <span className="text-xs text-muted">{soundOnly || shot.voice_timed && !shot.tts_stale ? `${shot.duration_sec.toFixed(1)} 秒` : "待配音定时"}</span>
            {canDelete && (
              <button
                type="button"
                disabled={deleting}
                onClick={onDelete}
                title="删除此镜头"
                className="flex size-[30px] items-center justify-center rounded-lg border border-transparent text-muted transition hover:border-red-200 hover:bg-red-50 hover:text-danger disabled:opacity-40"
              >
                <Trash2 className="size-3.5" />
              </button>
            )}
          </div>
        </div>
        {shot.recipe_name && <p className="text-xs text-muted">镜头配方 · <span className="font-semibold text-secondary">{shot.recipe_name}</span></p>}
        <p className="text-[12px] leading-relaxed text-secondary">{shotDescription(shot)}</p>
        {kt?.status === "failed" && (
          <div className="rounded-lg bg-red-50 p-2.5 text-[12px] text-danger">
            <p role="alert" className="break-words">{kt.error || "首帧生成失败"}</p>
            {canRecompose && <Button className="mt-2" size="sm" variant="outline" loading={regenLoading} onClick={() => void regenPlain(true)}>
              按原图简洁重绘
            </Button>}
            {import.meta.env.DEV && kt.request_id && <details className="mt-1.5"><summary>查看请求编号</summary><span className="font-mono break-all">{kt.request_id}</span></details>}
          </div>
        )}
        <details className="group rounded-lg border border-border-warm bg-canvas/50">
          <summary className="flex list-none items-center justify-between gap-2 px-2.5 py-1.5 text-[12px] font-medium text-secondary">
            <span>镜头设置与质检</span><ChevronDown className="size-3.5 transition group-open:rotate-180" />
          </summary>
          <div className="space-y-3 border-t border-border-warm p-2.5">
        {(shot.photo_elements_zh || shot.ai_elements_zh) && (
          <div className="space-y-1 text-[12px]">
            {shot.photo_elements_zh && (
              <div className="flex gap-1.5 text-success">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0" />
                <span>来自你的照片：{shot.photo_elements_zh}</span>
              </div>
            )}
            {shot.ai_elements_zh && (
              <div className="flex gap-1.5 text-coffee">
                <Sparkles className="mt-0.5 size-3.5 shrink-0" />
                <span>{shot.ai_elements_zh}</span>
              </div>
            )}
          </div>
        )}
        {!soundOnly && <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1">
            <TextRow
              label="口播字幕"
              value={draft.narration_text}
              limit={shot.char_limit}
              onChange={(v) => update({ narration_text: v, subtitle_text: v })}
            />
          </div>
          <VoiceButton url={shot.tts_url} duration={shot.tts_duration} />
        </div>}
        <TextRow label="画面贴片" value={draft.overlay_badge_text} limit={soundOnly ? 5 : 10} onChange={(v) => update({ overlay_badge_text: v })} placeholder={soundOnly ? "如现切鲜果" : "可选，如 ¥22"} />
        {error && <div role="alert" className="text-[12px] text-danger">保存失败，修改仍留在这里。{error} <button type="button" className="font-semibold underline" onClick={retry}>重试保存</button></div>}
        {saving && <p className="text-[11px] text-muted" role="status">保存中…</p>}
        {import.meta.env.DEV && <details className="text-[12px] text-muted">
          <summary>高级</summary>
          <label className="mt-2 block">拍摄指令
            <textarea className={clsx(inputCls, "min-h-16 resize-none text-[13px]")} value={draft.visual_description_zh} onChange={(e) => update({ visual_description_zh: e.target.value })} />
          </label>
          <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2.5 leading-relaxed">{kt?.prompt_used || shot.keyframe_prompt}</pre>
        </details>}

        {kt?.status === "succeeded" && kt.critic && shot.keyframe_url && (
          <CriticBox
            ratio={ratio}
            shot={shot}
            onFix={(fix) => {
              setFb(fix);
              setFbOpen(true);
            }}
            onChoose={async (aid) => {
              try {
                await api.chooseKeyframe(shot.id, aid);
                refresh();
              } catch (e) {
                toast(errMsg(e));
              }
            }}
          />
        )}
        {kt?.change_summary && kt.status !== "failed" && (
          <p className="rounded-lg bg-accent-soft/60 px-3 py-1.5 text-[12px] text-[#5A3726]">本次改动：{kt.change_summary}</p>
        )}
          </div>
        </details>
        {fbOpen && (
          <div className="rounded-xl border border-coffee/30 bg-accent-soft/30 p-3">
            <div className="mb-2 text-[12px] font-medium text-coffee">想怎么改？（不填就是换一张）</div>
            <div className="mb-2 flex flex-wrap gap-1.5">
              {chips.map((c) => (
                <button
                  key={c}
                  onClick={() => setFbChips((x) => (x.includes(c) ? x.filter((y) => y !== c) : [...x, c]))}
                  className={clsx("rounded-full px-2.5 py-0.5 text-[12px]", fbChips.includes(c) ? "bg-coffee text-surface" : "bg-surface text-coffee hover:bg-subtle")}
                >
                  {c}
                </button>
              ))}
            </div>
            <input
              className={clsx(inputCls, "h-8 py-1 text-[13px]")}
              placeholder="例如：桌面换成浅木色，杯子再放大一点"
              value={fb}
              onChange={(e) => setFb(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && regen()}
            />
            <div className="mt-2 flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setFbOpen(false)}>
                取消
              </Button>
              <Button size="sm" variant="ai" loading={regenLoading} onClick={regen}>
                {fb.trim() || fbChips.length ? "按意见重绘" : "换一张"}
              </Button>
            </div>
          </div>
        )}

        <div className="mt-auto flex gap-2 pt-1">
          <Button variant="outline" size="sm" className="flex-1" icon={<RefreshCw className="size-3.5" />} disabled={!!busy} onClick={() => setFbOpen((v) => !v)}>
            重绘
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
    <label className="flex items-center gap-2">
      <span className="w-14 shrink-0 text-[12px] text-muted">{label}</span>
      <input className={clsx(inputCls, "h-8 py-1 text-[13px]")} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      <Counter value={value} limit={limit} />
    </label>
  );
}

function VoiceButton({ url, duration }: { url: string | null; duration: number | null }) {
  const [playing, setPlaying] = useState(false);
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => audio.current?.pause(), []);
  if (!url) return null;
  return (
    <button
      title="试听本镜配音"
      onClick={() => {
        if (playing) {
          audio.current?.pause();
          setPlaying(false);
          return;
        }
        const a = new Audio(url);
        audio.current = a;
        a.onended = () => setPlaying(false);
        a.play().then(() => setPlaying(true)).catch(() => undefined);
      }}
      className="flex h-8 shrink-0 items-center gap-1 rounded-lg bg-subtle px-2 text-[12px] text-coffee hover:bg-strong"
    >
      {playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
      {duration ? `${duration.toFixed(1)}s` : ""}
    </button>
  );
}

function CriticBox({ shot, ratio, onFix, onChoose }: { shot: Shot; ratio: AspectRatio; onFix: (fix: string) => void; onChoose: (assetId: string) => void }) {
  const kt = shot.keyframe_task!;
  const c = kt.critic!;
  const cands = kt.candidates ?? [];
  const [open, setOpen] = useState(!c.passed);
  const activeIdx = Math.max(0, cands.findIndex((x) => x.url === shot.keyframe_url));
  const sc = c.scores.find((x) => x.index === activeIdx) ?? c.scores[0];
  return (
    <div className={clsx("rounded-xl border px-3 py-2 text-[12px]", c.passed ? "border-success/30 bg-green-50/60" : "border-warning/40 bg-amber-50")}>
      <button className="flex w-full items-center gap-1.5 text-left" onClick={() => setOpen(!open)}>
        <ShieldCheck className={clsx("size-3.5", c.passed ? "text-success" : "text-warning")} />
        <span className="font-medium text-coffee">
          AI 质检 {sc?.total.toFixed(1)}/10 {c.passed ? "· 通过" : "· 建议修改"}
        </span>
        <span className="ml-auto text-muted">{cands.length > 1 ? `${cands.length} 选 1` : ""}</span>
        <ChevronDown className={clsx("size-3.5 text-muted transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {sc && (
            <div className="flex flex-wrap gap-1.5">
              {c.has_ref && <Score label="商品一致" v={sc.product_fidelity} />}
              <Score label="无乱码文字" v={sc.text_artifacts} />
              <Score label="符合分镜" v={sc.intent_match} />
            </div>
          )}
          <p className="leading-relaxed text-secondary">{c.summary}</p>
          {sc?.issues?.length ? <p className="text-warning">问题：{sc.issues.join("；")}</p> : null}
          {cands.length > 1 && (
            <div className="flex gap-2">
              {cands.map((x, i) => {
                const s2 = c.scores.find((y) => y.index === i);
                return (
                  <button
                    key={x.asset_id}
                    onClick={() => i !== activeIdx && onChoose(x.asset_id)}
                    className={clsx("relative w-14 overflow-hidden rounded-md border-2", i === activeIdx ? "border-coffee" : "border-transparent opacity-70 hover:opacity-100")}
                    title={i === activeIdx ? "当前使用" : "改用这张"}
                  >
                    {x.url && <img src={x.url} className="w-full object-cover" style={{ aspectRatio: aspectCss(ratio) }} alt="" />}
                    <span className="absolute inset-x-0 bottom-0 bg-black/55 text-center text-[10px] text-surface">{s2?.total.toFixed(1) ?? "—"}</span>
                  </button>
                );
              })}
              <PickHint best={c.best} />
            </div>
          )}
          {c.fix && (
            <Button size="sm" variant="ai" icon={<RefreshCw className="size-3.5" />} onClick={() => onFix(c.fix)}>
              按质检意见重绘
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function PickHint({ best }: { best: number }) {
  return <span className="self-center text-[11px] text-muted">AI 推荐候选 {best + 1}，可点缩略图改用另一张</span>;
}

function Score({ label, v }: { label: string; v: number }) {
  return (
    <span className={clsx("rounded-full px-2 py-0.5", v >= 7 ? "bg-green-100 text-success" : v >= 5 ? "bg-amber-100 text-warning" : "bg-red-100 text-danger")}>
      {label} {v}
    </span>
  );
}
