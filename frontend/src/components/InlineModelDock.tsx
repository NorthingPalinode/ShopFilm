import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, ChevronDown, Cpu, Film, Image as ImageIcon, Loader2, Mic, Pause, Play, SlidersHorizontal, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useDebounced } from "../lib/hooks";
import type { ModelProfile, ModelSlot, ProjectState, VoiceOption } from "../lib/types";
import GlideSelect, { type GlideOption } from "./GlideSelect";
import { errMsg, inputCls, toast } from "./ui";

const usable = (p: ModelProfile) => p.is_mock || p.provider_type === "edge_tts" || p.has_api_key;

function formatProfileOption(p: ModelProfile): GlideOption {
  const ok = usable(p);
  const raw = p.label.replace(/（([^）]+)）/, "").trim();
  const parenMatch = p.label.match(/（([^）]+)）/);
  const parts = raw.split("·").map((s) => s.trim());
  const shortName = parts.length > 1 ? parts.slice(1).join(" · ") : raw;
  const vendor = parts.length > 1 ? parts[0] : p.provider_label;
  const shortVendor = vendor
    .replace("Agent Plan", "Plan")
    .replace("硅基流动", "硅基");

  let tag = !ok ? "未配 Key" : p.is_mock ? "Mock" : "";
  if (ok && !p.is_mock) {
    const note = parenMatch?.[1] ?? "";
    if (note.includes("推荐")) tag = shortVendor ? `${shortVendor} · 推荐` : "推荐";
    else if (note.includes("高速") || note.includes("极速") || note.includes("Fast")) tag = shortVendor ? `${shortVendor} · 高速` : "高速";
    else if (note.includes("旗舰")) tag = shortVendor ? `${shortVendor} · 旗舰` : "旗舰";
    else if (shortVendor) tag = shortVendor;
  }
  return {
    value: p.id,
    label: shortName,
    tag,
    disabled: !ok,
  };
}

const IMAGE_SIZE_OPTIONS: GlideOption[] = [
  { value: "1440x2560", label: "2K 高清", tag: "1440×2560" },
  { value: "1080x1920", label: "1080P 标准", tag: "1080×1920" },
  { value: "720x1280", label: "720P 快速", tag: "省时省费" },
];

const VIDEO_RES_SEEDANCE: GlideOption[] = [
  { value: "720p", label: "720p 高清", tag: "推荐" },
  { value: "480p", label: "480P" },
];

const VIDEO_RES_MINIMAX: GlideOption[] = [
  { value: "768p", label: "768P 高清", tag: "成片" },
  { value: "480p", label: "480P" },
];

const VIDEO_RES_CUSTOM: GlideOption[] = [
  { value: "1080p", label: "1080p 超清", tag: "高画质" },
  { value: "720p", label: "720p 高清", tag: "推荐" },
  { value: "480p", label: "480P" },
];

const LAST_FRAME_OPTIONS: GlideOption[] = [
  { value: "on", label: "首尾帧衔接", tag: "平滑过渡" },
  { value: "off", label: "仅首帧驱动", tag: "自由运镜" },
];

const SPEED_OPTIONS: GlideOption[] = [
  { value: "-20", label: "舒缓偏慢", tag: "-20" },
  { value: "-10", label: "稍慢", tag: "-10" },
  { value: "0", label: "正常语速", tag: "推荐" },
  { value: "10", label: "稍快", tag: "+10" },
  { value: "20", label: "紧凑明快", tag: "+20" },
];

export const SHOT_COUNT_OPTIONS: GlideOption[] = [
  { value: "3", label: "3 个镜头", tag: "约 15s" },
  { value: "4", label: "4 个镜头", tag: "推荐 · 20s" },
  { value: "5", label: "5 个镜头", tag: "约 25s" },
  { value: "6", label: "6 个镜头", tag: "约 24s" },
  { value: "7", label: "7 个镜头", tag: "约 28s" },
  { value: "8", label: "8 个镜头", tag: "快节奏 24s" },
];

// Distinctive glossy conic-gradient orbs per voice (matching reference voice card aesthetic)
const VOICE_ORBS: Record<string, string> = {
  "plan:vivi": "conic-gradient(from 45deg, #f1e9df, #b78761, #f3e6d8, #5A3726, #f1e9df)",
  "plan:xiaohe": "conic-gradient(from 30deg, #e0f2fe, #38bdf8, #bae6fd, #0284c7, #e0f2fe)",
  "plan:sisi": "conic-gradient(from 60deg, #ffedd5, #fb923c, #fed7aa, #ea580c, #ffedd5)",
  "plan:taozi": "conic-gradient(from 45deg, #fce7f3, #ec4899, #fbcfe8, #db2777, #fce7f3)",
  "edge:xiaoxiao": "conic-gradient(from 50deg, #dcfce7, #22c55e, #bbf7d0, #16a34a, #dcfce7)",
  "plan:yunzhou": "conic-gradient(from 45deg, #e2e8f0, #475569, #cbd5e1, #1e293b, #e2e8f0)",
  "plan:xuezhang": "conic-gradient(from 35deg, #fef3c7, #f59e0b, #fde68a, #d97706, #fef3c7)",
  "plan:liufei": "conic-gradient(from 40deg, #ede9fe, #6366f1, #c7d2fe, #4338ca, #ede9fe)",
};

function CnBadgeIcon() {
  return (
    <svg viewBox="0 0 20 20" className="size-3.5 shrink-0 rounded-full" aria-hidden="true">
      <circle cx="10" cy="10" r="10" fill="#de2910" />
      <polygon points="6.2,4.6 7.0,7.1 4.9,5.6 7.5,5.6 5.4,7.1" fill="#ffde00" />
      <circle cx="9.8" cy="4.2" r="0.7" fill="#ffde00" />
      <circle cx="11.2" cy="5.7" r="0.7" fill="#ffde00" />
      <circle cx="11.0" cy="7.7" r="0.7" fill="#ffde00" />
      <circle cx="9.5" cy="9.0" r="0.7" fill="#ffde00" />
    </svg>
  );
}

function useModelActions() {
  const qc = useQueryClient();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["project"] });
    qc.invalidateQueries({ queryKey: ["models"] });
    qc.invalidateQueries({ queryKey: ["voices"] });
  };
  const setActive = useMutation({
    mutationFn: ({ slot, pid }: { slot: ModelSlot; pid: string }) => api.setActiveModel(slot, pid),
    onSuccess: () => {
      refresh();
      toast("已切换模型，后续生成即刻生效", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
  const setOptions = useMutation({
    mutationFn: ({ slot, extra, pid }: { slot: ModelSlot; extra: Record<string, unknown>; pid?: string }) =>
      api.updateModelOptions(slot, extra, pid),
    onSuccess: () => {
      refresh();
      toast("已更新模型参数", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
  return { setActive, setOptions, refresh };
}

/** Compact inline model + cascading sub-option selector using GlideSelect. */
export function ModelControlGroup({
  slot,
  label,
  size = "sm",
  showSubOptions = true,
  placement = "bottom",
  align = "left",
  className,
}: {
  slot: Exclude<ModelSlot, "tts">;
  label?: string;
  size?: "sm" | "md";
  showSubOptions?: boolean;
  placement?: "top" | "bottom";
  align?: "left" | "right";
  className?: string;
}) {
  const models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const { setActive, setOptions } = useModelActions();

  const reg = models.data;
  const list = reg?.slots[slot] ?? [];
  const activeId = reg?.active[slot] ?? "";
  const activeProfile = list.find((p) => p.id === activeId);
  const options = list.map(formatProfileOption);

  const Icon = slot === "llm" ? Sparkles : slot === "image" ? ImageIcon : Film;
  const defaultLabel = slot === "llm" ? "文案模型" : slot === "image" ? "生图模型" : "视频模型";

  const isSeedance = (activeProfile?.model || "").toLowerCase().includes("seedance");
  const isMiniMax = activeProfile?.provider_type === "minimax_video";
  const curSize = String((activeProfile?.extra as Record<string, unknown> | undefined)?.size || "1440x2560");
  const curRes = String((activeProfile?.extra as Record<string, unknown> | undefined)?.resolution || "720p").toLowerCase();
  const curLastFrame = (activeProfile?.extra as Record<string, unknown> | undefined)?.supports_last_frame !== false ? "on" : "off";

  return (
    <div className={clsx("inline-flex flex-wrap items-center gap-2", className)}>
      <div className="inline-flex items-center gap-1.5">
        <span className="inline-flex items-center gap-1 text-[12px] font-medium text-muted">
          <Icon className="size-3.5 text-coffee" />
          {label ?? defaultLabel}
        </span>
        <GlideSelect
          options={options}
          value={activeId}
          disabled={!reg || setActive.isPending}
          onChange={(pid) => setActive.mutate({ slot, pid })}
          ariaLabel={label ?? defaultLabel}
          size={size}
          menuWidth={286}
          placement={placement}
          align={align}
          surfaceColor="var(--color-surface)"
          highlightColor="var(--color-subtle)"
          accentColor="#5A3726"
          textColor="var(--color-ink)"
          borderColor="var(--color-strong)"
        />
      </div>

      {/* Cascading follow-up options after selecting image model */}
      {showSubOptions && slot === "image" && activeProfile && !activeProfile.is_mock && (
        <div className="inline-flex items-center gap-1.5">
          <span className="text-[11px] text-muted">分辨率</span>
          <GlideSelect
            options={IMAGE_SIZE_OPTIONS}
            value={IMAGE_SIZE_OPTIONS.some((o) => o.value === curSize) ? curSize : "1440x2560"}
            disabled={setOptions.isPending}
            onChange={(val) => setOptions.mutate({ slot: "image", extra: { size: val }, pid: activeProfile.id })}
            ariaLabel="首帧生图分辨率"
            size={size}
            menuWidth={196}
            placement={placement}
            align={align}
            surfaceColor="var(--color-canvas)"
            highlightColor="var(--color-subtle)"
            accentColor="#5A3726"
            textColor="var(--color-ink)"
            borderColor="var(--color-strong)"
          />
        </div>
      )}

      {/* Cascading follow-up options after selecting video model */}
      {showSubOptions && slot === "video" && activeProfile && !activeProfile.is_mock && (
        <>
          <div className="inline-flex items-center gap-1.5">
            <span className="text-[11px] text-muted">分辨率</span>
            <GlideSelect
              options={isMiniMax ? VIDEO_RES_MINIMAX : isSeedance ? VIDEO_RES_SEEDANCE : VIDEO_RES_CUSTOM}
              value={curRes}
              disabled={setOptions.isPending}
              onChange={(val) => setOptions.mutate({ slot: "video", extra: { resolution: val }, pid: activeProfile.id })}
              ariaLabel="视频分辨率"
              size={size}
              menuWidth={180}
              placement={placement}
              align={align}
              surfaceColor="var(--color-canvas)"
              highlightColor="var(--color-subtle)"
              accentColor="#5A3726"
              textColor="var(--color-ink)"
              borderColor="var(--color-strong)"
            />
          </div>
          <div className="inline-flex items-center gap-1.5">
            <span className="text-[11px] text-muted">过渡</span>
            <GlideSelect
              options={LAST_FRAME_OPTIONS}
              value={curLastFrame}
              disabled={setOptions.isPending}
              onChange={(val) =>
                setOptions.mutate({ slot: "video", extra: { supports_last_frame: val === "on" }, pid: activeProfile.id })
              }
              ariaLabel="首尾帧衔接"
              size={size}
              menuWidth={196}
              placement={placement}
              align={align}
              surfaceColor="var(--color-canvas)"
              highlightColor="var(--color-subtle)"
              accentColor="#5A3726"
              textColor="var(--color-ink)"
              borderColor="var(--color-strong)"
            />
          </div>
        </>
      )}
    </div>
  );
}

/**
 * Descriptive Voice Card Picker (orb + voice description + trait/gender/language tags + instant audition)
 * Supports two modes:
 * - layout="expanded": renders the full 2-column voice card grid directly (used in Step 5 Audio tab)
 * - layout="popover": renders a compact trigger bar that expands the voice card grid cleanly (used in Step 3)
 */
export function VoiceControlGroup({
  data,
  size = "sm",
  layout = "popover",
  showCustomTone = false,
  className,
}: {
  data: ProjectState;
  size?: "sm" | "md";
  layout?: "popover" | "expanded";
  showCustomTone?: boolean;
  className?: string;
}) {
  const qc = useQueryClient();
  const voicesQ = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const state = voicesQ.data;
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [genderFilter, setGenderFilter] = useState<"all" | "female" | "male">("all");
  const [customStyle, setCustomStyle] = useState("");
  const [toneExpanded, setToneExpanded] = useState(false);
  const [playingKey, setPlayingKey] = useState<string | null>(null);
  const [loadingKey, setLoadingKey] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (state?.current.style !== undefined) setCustomStyle(state.current.style);
  }, [state?.current.style]);
  useEffect(() => () => audio.current?.pause(), []);

  const save = useMutation({
    mutationFn: api.setVoice,
    onSuccess: (s) => {
      qc.setQueryData(["voices"], s);
      qc.invalidateQueries({ queryKey: ["project"] });
      toast("已更新配音设置", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
  const saveLater = useDebounced((body: { style?: string; speech_rate?: number }) => save.mutate(body), 600);

  const currentVoice = state?.voices.find((v) => v.key === state?.current.key);
  const supportsStyle = currentVoice?.supports_style ?? true;

  const stylePresets = state?.style_presets ?? [];
  const styleOptions: GlideOption[] = [
    { value: "", label: "自然默认", tag: "通用" },
    ...stylePresets.map((p) => ({ value: p.text, label: p.label, tag: "语气" })),
  ];
  const matchedPreset = styleOptions.find((o) => o.value === (state?.current.style ?? "")) ? (state?.current.style ?? "") : "";

  const nearestRate = (() => {
    const r = state?.current.speech_rate ?? 0;
    const nums = [-20, -10, 0, 10, 20];
    return String(nums.reduce((a, b) => (Math.abs(b - r) < Math.abs(a - r) ? b : a), 0));
  })();

  const sampleText =
    data.shots
      .slice(0, 2)
      .map((s) => s.narration_text)
      .filter(Boolean)
      .join("。") || undefined;

  async function auditionVoice(vKey: string) {
    if (playingKey === vKey) {
      audio.current?.pause();
      setPlayingKey(null);
      return;
    }
    setLoadingKey(vKey);
    try {
      const { url } = await api.previewVoice({
        key: vKey,
        style: customStyle,
        speech_rate: state?.current.speech_rate ?? 0,
        text: sampleText,
      });
      audio.current?.pause();
      const a = new Audio(url);
      audio.current = a;
      a.onended = () => setPlayingKey(null);
      await a.play();
      setPlayingKey(vKey);
    } catch (e) {
      toast(errMsg(e));
    } finally {
      setLoadingKey(null);
    }
  }

  const filteredVoices = (state?.voices ?? []).filter((v) => genderFilter === "all" || v.gender === genderFilter);

  const renderVoiceCards = () => (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center gap-1.5">
        {(
          [
            ["all", "全部音色"],
            ["female", "女性"],
            ["male", "男性"],
          ] as const
        ).map(([g, label]) => (
          <button
            key={g}
            type="button"
            onClick={() => setGenderFilter(g)}
            className={clsx(
              "rounded-full px-3 py-1 text-[12px] font-medium transition",
              genderFilter === g ? "bg-coffee text-subtle" : "border border-border-warm bg-surface text-secondary hover:bg-subtle/60",
            )}
          >
            {label}
          </button>
        ))}
        <span className="ml-1 text-[11.5px] text-muted">点击左侧圆球试听声音质感，点击卡片直接选用</span>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2">
        {filteredVoices.map((v) => (
          <VoiceCard
            key={v.key}
            voice={v}
            active={v.key === state?.current.key}
            playing={playingKey === v.key}
            loading={loadingKey === v.key}
            onSelect={() => {
              if (!v.available || v.key === state?.current.key) return;
              save.mutate({ key: v.key });
            }}
            onPreview={() => v.available && auditionVoice(v.key)}
          />
        ))}
      </div>
    </div>
  );

  const toneAndSpeedRow = (
    <div className="flex flex-wrap items-center gap-2">
      {layout === "popover" && (
        <div className="inline-flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1 text-[12px] font-medium text-muted">
            <Mic className="size-3.5 text-coffee" />
            配音
          </span>
          <button
            type="button"
            onClick={() => setDrawerOpen((v) => !v)}
            className={clsx(
              "inline-flex h-[30px] items-center gap-2 rounded-lg border px-2.5 text-[12.5px] font-medium text-coffee transition",
              drawerOpen ? "border-coffee bg-accent-soft/40 ring-2 ring-coffee/15" : "border-strong bg-surface hover:bg-subtle/50",
            )}
          >
            <span
              className="size-4 shrink-0 rounded-full shadow-inner"
              style={{ background: VOICE_ORBS[currentVoice?.key ?? "plan:vivi"] ?? VOICE_ORBS["plan:vivi"] }}
            />
            <span className="max-w-[140px] truncate">{currentVoice?.name ?? data.providers.tts.model}</span>
            <ChevronDown className={clsx("size-3.5 text-muted transition", drawerOpen && "rotate-180")} />
          </button>
        </div>
      )}

      {supportsStyle && (
        <div className="inline-flex items-center gap-1.5">
          <span className="text-[11px] text-muted">语气</span>
          <GlideSelect
            options={styleOptions}
            value={matchedPreset}
            disabled={!state || save.isPending}
            onChange={(val) => {
              setCustomStyle(val);
              save.mutate({ style: val });
            }}
            ariaLabel="配音语气"
            size={size}
            menuWidth={176}
            surfaceColor="var(--color-canvas)"
            highlightColor="var(--color-subtle)"
            accentColor="#5A3726"
            textColor="var(--color-ink)"
            borderColor="var(--color-strong)"
          />
        </div>
      )}

      <div className="inline-flex items-center gap-1.5">
        <span className="text-[11px] text-muted">语速</span>
        <GlideSelect
          options={SPEED_OPTIONS}
          value={nearestRate}
          disabled={!state || save.isPending}
          onChange={(val) => save.mutate({ speech_rate: Number(val) })}
          ariaLabel="配音语速"
          size={size}
          menuWidth={172}
          surfaceColor="var(--color-canvas)"
          highlightColor="var(--color-subtle)"
          accentColor="#5A3726"
          textColor="var(--color-ink)"
          borderColor="var(--color-strong)"
        />
      </div>

      {layout === "popover" && currentVoice && (
        <button
          type="button"
          onClick={() => auditionVoice(currentVoice.key)}
          disabled={loadingKey === currentVoice.key}
          className="inline-flex h-[30px] items-center gap-1 rounded-lg border border-border-warm bg-surface px-2.5 text-[12px] font-medium text-coffee transition hover:border-strong hover:bg-subtle/50 disabled:opacity-45"
          title="试听当前音色"
        >
          {loadingKey === currentVoice.key ? (
            <Loader2 className="size-3.5 animate-spin text-coffee" />
          ) : playingKey === currentVoice.key ? (
            <Pause className="size-3.5 text-coffee" />
          ) : (
            <Play className="size-3.5 text-coffee" />
          )}
          {playingKey === currentVoice.key ? "停止" : "试听"}
        </button>
      )}

      {showCustomTone && supportsStyle && (
        <button
          type="button"
          onClick={() => setToneExpanded((v) => !v)}
          className="inline-flex h-[30px] items-center gap-1 rounded-lg px-2 text-[12px] text-muted transition hover:bg-subtle/60 hover:text-coffee"
        >
          <SlidersHorizontal className="size-3" />
          {toneExpanded ? "收起语气词" : "自定义语气"}
        </button>
      )}
    </div>
  );

  return (
    <div className={clsx("space-y-3", layout === "popover" && drawerOpen && "w-full", className)}>
      {toneAndSpeedRow}

      {showCustomTone && supportsStyle && toneExpanded && (
        <input
          className={clsx(inputCls, "h-9 text-[12.5px]")}
          placeholder="自定义语气指令，如：像街角小店老板跟熟客随口聊天，轻松自然、带点笑意"
          value={customStyle}
          onChange={(e) => {
            setCustomStyle(e.target.value);
            saveLater({ style: e.target.value });
          }}
        />
      )}

      {layout === "expanded" && renderVoiceCards()}
      {layout === "popover" && drawerOpen && (
        <div className="rounded-2xl border border-border-warm bg-canvas/70 p-3.5">{renderVoiceCards()}</div>
      )}
    </div>
  );
}

function VoiceCard({
  voice,
  active,
  playing,
  loading,
  onSelect,
  onPreview,
}: {
  voice: VoiceOption;
  active: boolean;
  playing: boolean;
  loading: boolean;
  onSelect: () => void;
  onPreview: () => void;
}) {
  const orb = VOICE_ORBS[voice.key] ?? VOICE_ORBS["plan:vivi"];
  const tags = voice.tags?.length ? voice.tags : [voice.gender === "female" ? "女性" : "男性", "中文"];

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onSelect}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect();
        }
      }}
      className={clsx(
        "group flex flex-col gap-2.5 rounded-2xl border bg-surface p-3.5 text-left transition",
        active
          ? "border-coffee bg-accent-soft/20 ring-1 ring-coffee/25 shadow-sm"
          : "border-border-warm hover:border-strong hover:shadow-sm",
        !voice.available && "cursor-not-allowed opacity-50",
      )}
    >
      <div className="flex items-start gap-3">
        {/* Glossy gradient orb with play/pause trigger */}
        <button
          type="button"
          disabled={!voice.available || loading}
          onClick={(e) => {
            e.stopPropagation();
            onPreview();
          }}
          title={playing ? "停止试听" : "点击试听此声音"}
          className="relative flex size-12 shrink-0 items-center justify-center rounded-full shadow-inner ring-1 ring-black/5 transition hover:scale-105 active:scale-95"
          style={{ background: orb }}
        >
          <span
            className={clsx(
              "flex size-7 items-center justify-center rounded-full bg-black/35 text-surface backdrop-blur-[2px] transition",
              playing || loading ? "opacity-100" : "opacity-0 group-hover:opacity-100",
            )}
          >
            {loading ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : playing ? (
              <Pause className="size-3.5" />
            ) : (
              <Play className="ml-0.5 size-3.5" />
            )}
          </span>
        </button>

        {/* Title + full sound timbre description */}
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-[14px] font-semibold text-ink">{voice.name}</span>
            {active && (
              <span className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-coffee px-2 py-0.5 text-[11px] font-medium text-surface">
                <Check className="size-3" /> 已选
              </span>
            )}
          </div>
          <p className="mt-1 text-[12.5px] leading-relaxed text-muted">
            {voice.available ? voice.desc : "未配置对应 API Key，暂不可用"}
          </p>
        </div>
      </div>

      {/* Bottom rounded trait / gender / language pill chips (matching reference card) */}
      <div className="flex flex-wrap items-center gap-1.5">
        {tags.map((t) => (
          <span
            key={t}
            className="inline-flex items-center gap-1 rounded-full border border-border-warm bg-canvas/55 px-2.5 py-0.5 text-[11.5px] text-secondary"
          >
            {t === "中文" && <CnBadgeIcon />}
            {t}
          </span>
        ))}
        <button
          type="button"
          disabled={!voice.available || loading}
          onClick={(e) => {
            e.stopPropagation();
            onPreview();
          }}
          className="ml-auto inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium text-coffee transition hover:bg-accent-soft/70 disabled:opacity-40"
        >
          {playing ? "停止" : "试听"}
        </button>
      </div>
    </div>
  );
}

/** Clean inline container for placing model & parameter selectors inside a page card or toolbar. */
export function InlineSettingsStrip({
  title,
  children,
  className,
}: {
  title?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={clsx(
        "flex flex-wrap items-center gap-x-4 gap-y-2.5 rounded-xl border border-border-warm/90 bg-canvas/75 px-3.5 py-2.5",
        className,
      )}
    >
      {title && (
        <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-coffee">
          <Cpu className="size-3.5 text-coffee" />
          {title}
        </span>
      )}
      {children}
    </div>
  );
}
