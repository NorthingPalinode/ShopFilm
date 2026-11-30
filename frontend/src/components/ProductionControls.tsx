import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, Clapperboard, Mic, Monitor, Pause, Play, Sparkles, type LucideIcon } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { useProjectAction } from "../lib/hooks";
import { timeRange } from "../lib/production";
import type { ModelProfile, ProjectSettings, ProjectState } from "../lib/types";
import { ModelSettingsModal } from "./ModelSettingsModal";
import { errMsg, inputCls, Spinner, toast } from "./ui";
import "./ProductionControls.css";

const MENU_GUTTER = 16;
const MENU_GAP = 8;

export function ChoiceMenu({ title, label, icon: Icon, model, children }: { title: string; label?: string; icon: LucideIcon; model?: boolean; children: (close: () => void) => ReactNode }) {
  const ref = useRef<HTMLDetailsElement>(null);
  const triggerRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);

  const closeAndFocus = () => {
    triggerRef.current?.focus({ preventScroll: true });
    if (ref.current) ref.current.open = false;
  };

  useLayoutEffect(() => {
    const details = ref.current;
    const menu = menuRef.current;
    if (!open || !details || !menu) return;

    const desktop = window.matchMedia("(min-width: 768px)");
    const positionMenu = () => {
      if (!details.open || !desktop.matches) return;
      const { left, top, bottom } = details.getBoundingClientRect();
      const { clientWidth, clientHeight } = document.documentElement;
      if (bottom <= 0 || top >= clientHeight) {
        details.open = false;
        return;
      }

      const above = top - MENU_GAP - MENU_GUTTER;
      const below = clientHeight - bottom - MENU_GAP - MENU_GUTTER;
      const height = Math.min(menu.scrollHeight + menu.offsetHeight - menu.clientHeight, clientHeight * 0.51);
      const opensUp = below < height && above > below;
      const menuLeft = Math.max(MENU_GUTTER, Math.min(left, clientWidth - menu.offsetWidth - MENU_GUTTER));
      menu.dataset.side = opensUp ? "top" : "bottom";
      menu.style.setProperty("--menu-room", `${Math.max(0, opensUp ? above : below)}px`);
      menu.style.setProperty("--menu-shift", `${menuLeft - left}px`);
    };

    const dismissOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !details.contains(event.target)) details.open = false;
    };

    positionMenu();
    const observer = new ResizeObserver(positionMenu);
    observer.observe(details);
    observer.observe(menu);
    document.addEventListener("pointerdown", dismissOutside, true);
    window.addEventListener("resize", positionMenu);
    window.addEventListener("scroll", positionMenu, { passive: true });
    return () => {
      observer.disconnect();
      document.removeEventListener("pointerdown", dismissOutside, true);
      window.removeEventListener("resize", positionMenu);
      window.removeEventListener("scroll", positionMenu);
    };
  }, [open]);

  return (
    <details
      className="control-menu"
      ref={ref}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false;
      }}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || e.defaultPrevented || !e.currentTarget.open) return;
        e.preventDefault();
        closeAndFocus();
      }}
    >
      <summary ref={triggerRef} className="control-chip" aria-label={label ? `${label}：${title}` : undefined}>
        <Icon className={`size-4 ${model ? "text-model-star" : "text-secondary"}`} />
        <span className="min-w-0 grow">{title}</span>
        <ChevronDown aria-hidden="true" className="control-chevron size-4 text-muted" />
      </summary>
      <div ref={menuRef} className="control-options">{children(closeAndFocus)}</div>
    </details>
  );
}

export type VideoChoice = { profileId: string; resolution: string; name: string };

export function useVideoChoices() {
  return useQuery({
    queryKey: ["models"],
    queryFn: api.models,
    select: (registry) => {
      const choices = registry.slots.video
        .filter((p) => !p.is_mock)
        .filter((p) => p.id !== "preset_ark_seedance_25_flash"
          || !registry.slots.video.some((item) => item.id === "preset_plan_seedance_25_flash" && item.has_api_key))
        .flatMap((p) => (p.video_options ?? []).map((option) => ({
          ...option,
          profileId: p.id,
          name: p.display_name ?? p.model,
          available: p.has_api_key,
          hasLastFrame: p.extra.supports_last_frame === true,
          preferred: (typeof p.extra.resolution === "string" ? p.extra.resolution.toLowerCase() : p.video_options?.[0]?.resolution) === option.resolution,
          active: p.id === registry.active.video,
        })));
      const active = choices.find((c) => c.active && c.preferred && c.available && !c.profileId.startsWith("preset_ark_seedance_"))
        ?? choices.find((c) => c.available && !c.profileId.startsWith("preset_ark_seedance_"))
        ?? choices.find((c) => c.active && c.preferred && c.available)
        ?? choices.find((c) => c.available);
      return { active, choices };
    },
  });
}

export function VideoMenu({ current, choose, openSettings, lastFrame }: {
  current?: VideoChoice;
  choose: (choice: VideoChoice) => void;
  openSettings: () => void;
  lastFrame?: { enabled: boolean; change: (enabled: boolean) => void };
}) {
  const { data } = useVideoChoices();
  const choices = data?.choices ?? [];
  const models = new Map<string, (typeof choices)[number]>();
  for (const choice of choices) {
    if (!models.has(choice.profileId) || choice.preferred) models.set(choice.profileId, choice);
  }
  const resolutions = choices.filter((choice) => choice.profileId === current?.profileId);
  const modelLabel = (choice: VideoChoice) => [choice.name, choice.resolution.toUpperCase()].filter(Boolean).join(" · ");

  return (
    <>
      <ChoiceMenu title={current ? current.name || modelLabel(current) : "选择视频模型"} label="视频模型" icon={Sparkles} model>
        {(close) => <>
          <p className="menu-label">视频模型</p>
          {[...models.values()].map((option) => {
            const matching = choices.find((item) => item.profileId === option.profileId && item.resolution === current?.resolution) ?? option;
            return <button key={option.profileId} type="button" className="menu-option" aria-pressed={current?.profileId === option.profileId} disabled={!option.available} onClick={() => {
              choose(matching);
              close();
            }}>
              <span className="min-w-0"><b>{modelLabel(matching)}</b>{!option.available && <small>未配置</small>}</span>
            </button>;
          })}
          <button type="button" className="menu-footer" onClick={() => { close(); openSettings(); }}>全部模型设置</button>
        </>}
      </ChoiceMenu>
      <ChoiceMenu title={current?.resolution ? current.resolution.toUpperCase() : "选择分辨率"} label="分辨率" icon={Monitor}>
        {(close) => <>
          <p className="menu-label">分辨率</p>
          {resolutions.map((option) => (
            <button key={option.resolution} type="button" className="menu-option" aria-pressed={current?.resolution === option.resolution} disabled={!option.available} onClick={() => { choose(option); close(); }}>
              <span className="min-w-0"><b>{option.resolution.toUpperCase()}</b><small>{option.description}</small></span>
              <span className="menu-time">约 {timeRange(...option.seconds)}/镜</span>
            </button>
          ))}
          {!resolutions.length && <p className="menu-label">请选择视频模型</p>}
          {lastFrame && <label className="my-2 flex items-center gap-2 border-t border-border-warm px-2 pt-2 text-sm">
            <input className="accent-coffee" type="checkbox" checked={lastFrame.enabled} onChange={(e) => lastFrame.change(e.target.checked)} />支持时使用首尾帧衔接
          </label>}
        </>}
      </ChoiceMenu>
    </>
  );
}

export function ShotCountMenu({ count, choose, duration, durations }: {
  count: number;
  choose: (count: number) => void;
  duration?: number;
  durations?: Record<number, number>;
}) {
  const currentDuration = duration ?? durations?.[count];
  return (
    <ChoiceMenu title={`${count} 镜${currentDuration === undefined ? "" : ` · 约 ${currentDuration} 秒`}`} icon={Clapperboard}>
      {(close) => (
        <>
          <p className="menu-label">镜头数</p>
          <div className="grid grid-cols-3 gap-1.5 p-1 sm:grid-cols-6">
            {[3, 4, 5, 6, 7, 8].map((n) => {
              const seconds = n === count ? currentDuration : durations?.[n];
              return <button key={n} type="button" className="menu-segment" aria-pressed={n === count} onClick={() => { choose(n); close(); }}>
                <b>{n} 镜</b>{seconds !== undefined && <small>{seconds} 秒</small>}
              </button>;
            })}
          </div>
        </>
      )}
    </ChoiceMenu>
  );
}

export function VoiceMenu({ voice, choose, options }: {
  voice: string | null;
  choose: (key: string | null) => void;
  options?: { rate: number | null; style: string | null; text: string; save: (settings: Partial<ProjectSettings>) => void };
}) {
  const state = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const [audition, setAudition] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  useEffect(() => () => audio.current?.pause(), []);
  const rate = options?.rate ?? state.data?.current.speech_rate ?? 0;
  const style = options?.style ?? state.data?.current.style ?? "";
  const preview = useMutation({
    mutationFn: (key: string) => api.previewVoice({ key, style, speech_rate: rate, text: options?.text || undefined }),
    onMutate: (key) => { audio.current?.pause(); setAudition(key); },
    onSuccess: async ({ url }, key) => {
      audio.current = new Audio(url);
      audio.current.onended = () => setPlaying(null);
      try { await audio.current.play(); setPlaying(key); } catch { toast("无法播放试听"); }
    },
    onError: (error) => toast(errMsg(error)),
    onSettled: () => setAudition(null),
  });
  const name = state.data?.voices.find((item) => item.key === (voice ?? state.data?.current.key))?.name.split(" · ").at(-1);
  return (
    <ChoiceMenu title={options ? `${name ?? "配音"} · ${rate < 0 ? "慢速" : rate > 0 ? "较快" : "正常语速"}` : `配音 · ${name ?? (import.meta.env.DEV && state.data?.current.profile_id === "preset_mock_tts" ? "MOCK" : "默认")}`} icon={Mic}>
      {(close) => (
        <>
          <p className="menu-label">配音音色</p>
          <button className="menu-option" aria-pressed={voice === null} onClick={() => { choose(null); close(); }}>
            <b>默认音色</b>{voice === null && <Check className="ml-auto size-4" />}
          </button>
          {state.data?.voices.map((item) => (
            <div key={item.key} className="flex items-center gap-2">
              <button className="menu-option flex-1" aria-pressed={voice === item.key} disabled={!item.available} onClick={() => { choose(item.key); close(); }}>
                <span><b>{item.name}</b><small>{item.desc}</small></span>
              </button>
              <button className="grid size-8 shrink-0 place-items-center rounded-full border border-border-warm" aria-label={`${playing === item.key ? "暂停" : "试听"} ${item.name}`} disabled={!item.available || preview.isPending} onClick={() => {
                if (playing === item.key) { audio.current?.pause(); setPlaying(null); }
                else preview.mutate(item.key);
              }}>
                {audition === item.key ? <Spinner /> : playing === item.key ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
              </button>
            </div>
          ))}
          {options && <div className="mt-2 grid gap-2 border-t border-border-warm px-2 pt-2 text-sm">
            <label>语速
              <select className={inputCls} value={rate} onChange={(e) => options.save({ speech_rate: Number(e.target.value) })}>
                {[...new Set([-20, -10, 0, 10, 20, rate])].sort((a, b) => a - b).map((speed) => <option key={speed} value={speed}>{speed ? `${speed > 0 ? "+" : ""}${speed}%` : "正常"}</option>)}
              </select>
            </label>
            <label>语气预设
              <select className={inputCls} value={style} onChange={(e) => options.save({ voice_style: e.target.value })}>
                <option value="">自然默认</option>
                {state.data?.style_presets.map((preset) => <option value={preset.text} key={preset.label}>{preset.label}</option>)}
                {style && !state.data?.style_presets.some((preset) => preset.text === style) && <option value={style}>自定义</option>}
              </select>
            </label>
            <label>自定义语气
              <input key={style} defaultValue={style} className={inputCls} placeholder="像和熟客随口聊天" onBlur={(e) => { if (e.target.value !== style) options.save({ voice_style: e.target.value }); }} />
            </label>
          </div>}
        </>
      )}
    </ChoiceMenu>
  );
}

const IMAGE_SIZES = [["1440x2560", "2K"], ["1080x1920", "1080P"], ["720x1280", "720P"]];
function imageName(profile: ModelProfile) {
  if (profile.is_mock) return "Pillow";
  return profile.model.replace(/^doubao-seedream-/, "Seedream ").replace("5-0-pro", "5.0 Pro").replace("-flash", " Flash");
}

export function ProfileMenu({ slot }: { slot: "llm" | "image" }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["models"], queryFn: api.models });
  const profile = query.data?.slots[slot].find((item) => item.id === query.data?.active[slot]);
  const [open, setOpen] = useState(false);
  const update = useMutation({
    mutationFn: async ({ id, size }: { id: string; size?: string }) => {
      if (size) await api.updateModelOptions(slot, { size }, id);
      return api.setActiveModel(slot, id);
    },
    onSuccess: ({ registry, providers }) => {
      client.setQueryData(["models"], registry);
      client.setQueryData(["providers"], providers);
      void client.invalidateQueries({ queryKey: ["project"] });
    },
    onError: (error) => toast(errMsg(error)),
  });
  const label = (p: ModelProfile, size?: string) => {
    if (p.is_mock && !import.meta.env.DEV) return slot === "llm" ? "选择创意模型" : "选择首帧模型";
    return slot === "llm" ? p.label : `${imageName(p)} · ${p.is_mock ? "1080P · MOCK" : IMAGE_SIZES.find(([key]) => key === (size ?? p.extra.size))?.[1] ?? p.extra.size ?? "2K"}`;
  };
  return <>
    <ChoiceMenu title={profile ? label(profile) : "选择模型"} icon={Sparkles} model>
      {(close) => <>
        <p className="menu-label">{slot === "llm" ? "文本与识图模型" : "首帧模型 · 分辨率"}</p>
        {query.data?.slots[slot].filter((item) => import.meta.env.DEV || !item.is_mock).flatMap((item) => (slot === "image" && !item.is_mock ? IMAGE_SIZES.map(([size]) => size) : [undefined]).map((size) => (
          <button key={`${item.id}:${size}`} className="menu-option" aria-pressed={item.id === profile?.id && (!size || size === profile.extra.size)} disabled={!item.has_api_key && !item.is_mock} onClick={() => { update.mutate({ id: item.id, size }); close(); }}>
            <span><b>{label(item, size)}</b><small>{item.description}</small></span>
          </button>
        )))}
        <button className="menu-footer" onClick={() => { close(); setOpen(true); }}>全部模型设置</button>
      </>}
    </ChoiceMenu>
    <ModelSettingsModal open={open} onClose={() => setOpen(false)} />
  </>;
}

export function ProjectVideoMenu({ data }: { data: ProjectState }) {
  const [open, setOpen] = useState(false);
  const query = useVideoChoices();
  const { project } = data;
  const change = useProjectAction(project.id, (settings: Partial<ProjectSettings>) => api.patchProject(project.id, settings));
  const current = query.data?.choices.find((item) => item.profileId === (project.video_profile_id ?? data.providers.video.profile_id)
    && (project.video_resolution ? item.resolution === project.video_resolution.toLowerCase() : item.preferred));
  const fallback = data.providers.video.is_mock ? undefined
    : { profileId: data.providers.video.profile_id ?? "", name: data.providers.video.model, resolution: project.video_resolution ?? "" };
  return <><VideoMenu current={current ?? fallback}
    choose={(choice) => change.mutate({ video_profile_id: choice.profileId, video_resolution: choice.resolution })}
    openSettings={() => setOpen(true)}
    lastFrame={current?.hasLastFrame ? { enabled: project.video_last_frame ?? true, change: (video_last_frame) => change.mutate({ video_last_frame }) } : undefined}
  /><ModelSettingsModal open={open} onClose={() => setOpen(false)} /></>;
}

export function ProjectVoiceMenu({ data }: { data: ProjectState }) {
  const { project, shots } = data;
  const change = useProjectAction(project.id, (values: Partial<ProjectSettings>) => api.patchProject(project.id, values));
  return <VoiceMenu voice={project.voice_key} choose={(voice_key) => change.mutate({ voice_key })} options={{
    rate: project.speech_rate ?? null,
    style: project.voice_style ?? null,
    text: shots.slice(0, 2).map((shot) => shot.narration_text).filter(Boolean).join("。"),
    save: (values) => change.mutate(values),
  }} />;
}
