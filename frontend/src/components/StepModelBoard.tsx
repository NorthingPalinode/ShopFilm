import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, ChevronDown, Cpu, Loader2, Mic, Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useDebounced } from "../lib/hooks";
import type { ModelProfile, ModelSlot, ProjectState, VoiceOption, VoiceState } from "../lib/types";
import { errMsg, inputCls, toast } from "./ui";

type Item = { slot: ModelSlot; purpose: string };

const STEP_ITEMS: Record<number, Item[]> = {
  1: [{ slot: "llm", purpose: "识图 · 整理商品信息（需支持图片输入）" }],
  2: [{ slot: "llm", purpose: "构思创意方案" }],
  3: [
    { slot: "llm", purpose: "拆分镜 · 写口播" },
    { slot: "image", purpose: "生成首帧图" },
    { slot: "tts", purpose: "配音" },
  ],
  4: [{ slot: "video", purpose: "图生视频" }],
  5: [
    { slot: "llm", purpose: "按意见改写提示词" },
    { slot: "video", purpose: "单镜重拍" },
    { slot: "tts", purpose: "配音" },
  ],
};

const usable = (p: ModelProfile) => p.is_mock || p.provider_type === "edge_tts" || p.has_api_key;

function useRefreshAfterModelChange() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["project"] });
    qc.invalidateQueries({ queryKey: ["models"] });
    qc.invalidateQueries({ queryKey: ["voices"] });
  };
}

export function StepModelBoard({ step, data }: { step: number; data: ProjectState }) {
  const items = STEP_ITEMS[step] ?? [];
  const [open, setOpen] = useState(true);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const models = useQuery({ queryKey: ["models"], queryFn: api.models });
  const voices = useQuery({ queryKey: ["voices"], queryFn: api.voices, enabled: items.some((i) => i.slot === "tts") });
  const refresh = useRefreshAfterModelChange();
  const setActive = useMutation({
    mutationFn: ({ slot, pid }: { slot: ModelSlot; pid: string }) => api.setActiveModel(slot, pid),
    onSuccess: () => {
      refresh();
      toast("已切换模型，之后的生成将使用新模型", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });
  if (!items.length) return null;
  const reg = models.data;

  return (
    <div className="mb-5 rounded-2xl border border-border-warm bg-surface/70 shadow-card">
      <button className="flex w-full items-center gap-2 px-4 py-2.5 text-left" onClick={() => setOpen(!open)}>
        <Cpu className="size-4 text-coffee" />
        <span className="text-[13px] font-semibold text-coffee">本步使用的模型</span>
        {!open && (
          <span className="truncate text-[12px] text-muted">
            {items
              .map((it) => (it.slot === "tts" ? `配音：${data.providers.tts.model}` : `${it.purpose.split(" ")[0]}：${data.providers[it.slot].model}`))
              .join(" ｜ ")}
          </span>
        )}
        <span className="ml-auto text-[11px] text-muted">切换后对之后的生成生效</span>
        <ChevronDown className={clsx("size-4 text-muted transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className="border-t border-border-warm px-4 py-3">
          <div className="grid gap-3 md:grid-cols-[repeat(auto-fit,minmax(240px,1fr))]">
            {items.map((it) =>
              it.slot === "tts" ? (
                <div key="tts">
                  <div className="mb-1 text-[12px] text-muted">{it.purpose}</div>
                  <button
                    className={clsx(inputCls, "flex items-center gap-2 text-left")}
                    onClick={() => setVoiceOpen(!voiceOpen)}
                  >
                    <Mic className="size-4 text-coffee" />
                    <span className="truncate">{voices.data?.current.label ?? data.providers.tts.model}</span>
                    <span className="ml-auto text-[12px] text-coffee">{voiceOpen ? "收起" : "选音色 / 语气"}</span>
                  </button>
                </div>
              ) : (
                <div key={it.slot + it.purpose}>
                  <div className="mb-1 text-[12px] text-muted">{it.purpose}</div>
                  <select
                    className={inputCls}
                    value={reg?.active[it.slot] ?? ""}
                    disabled={!reg || setActive.isPending}
                    onChange={(e) => setActive.mutate({ slot: it.slot, pid: e.target.value })}
                  >
                    {(reg?.slots[it.slot] ?? []).map((p) => (
                      <option key={p.id} value={p.id} disabled={!usable(p)}>
                        {p.label}
                        {!usable(p) ? "（未配置 Key）" : ""}
                      </option>
                    ))}
                  </select>
                </div>
              ),
            )}
          </div>
          {voiceOpen && voices.data && <VoicePanel state={voices.data} data={data} />}
        </div>
      )}
    </div>
  );
}

function VoicePanel({ state, data }: { state: VoiceState; data: ProjectState }) {
  const cur = state.voices.find((v) => v.key === state.current.key);
  const [gender, setGender] = useState<"female" | "male">(cur?.gender ?? "female");
  const [style, setStyle] = useState(state.current.style);
  const [rate, setRate] = useState(state.current.speech_rate);
  const [playing, setPlaying] = useState<string | null>(null);
  const [loading, setLoading] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const qc = useQueryClient();

  useEffect(() => () => audio.current?.pause(), []);

  const save = useMutation({
    mutationFn: api.setVoice,
    onSuccess: (s) => {
      qc.setQueryData(["voices"], s);
      qc.invalidateQueries({ queryKey: ["project"] });
    },
    onError: (e) => toast(errMsg(e)),
  });
  const saveLater = useDebounced((body: { style?: string; speech_rate?: number }) => save.mutate(body), 600);

  const sampleText =
    data.shots
      .slice(0, 2)
      .map((s) => s.narration_text)
      .filter(Boolean)
      .join("。") || undefined;

  async function preview(v: VoiceOption) {
    if (playing === v.key) {
      audio.current?.pause();
      setPlaying(null);
      return;
    }
    setLoading(v.key);
    try {
      const { url } = await api.previewVoice({ key: v.key, style, speech_rate: rate, text: sampleText });
      audio.current?.pause();
      const a = new Audio(url);
      audio.current = a;
      a.onended = () => setPlaying(null);
      await a.play();
      setPlaying(v.key);
    } catch (e) {
      toast(errMsg(e));
    } finally {
      setLoading(null);
    }
  }

  const supportsStyle = cur?.supports_style ?? true;
  const list = state.voices.filter((v) => v.gender === gender);

  return (
    <div className="mt-3 rounded-xl bg-canvas p-3">
      <div className="mb-2 flex items-center gap-2">
        {(["female", "male"] as const).map((g) => (
          <button
            key={g}
            onClick={() => setGender(g)}
            className={clsx(
              "rounded-full px-3 py-1 text-[12px]",
              gender === g ? "bg-coffee text-subtle" : "bg-surface text-coffee hover:bg-subtle",
            )}
          >
            {g === "female" ? "女声" : "男声"}
          </button>
        ))}
        <span className="ml-2 text-[11px] text-muted">
          点 ▶ 试听{sampleText ? "（用本项目口播）" : ""}，点卡片选用。整段一次合成，镜头之间语气连贯。
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {list.map((v) => {
          const active = v.key === state.current.key;
          return (
            <div
              key={v.key}
              role="button"
              tabIndex={0}
              onClick={() => v.available && !active && save.mutate({ key: v.key }, { onSuccess: () => toast(`已选用「${v.name}」`, "info") })}
              className={clsx(
                "flex items-start gap-2 rounded-xl border bg-surface px-3 py-2.5 transition",
                active ? "border-coffee ring-2 ring-coffee/20" : "border-border-warm hover:border-strong",
                !v.available && "cursor-not-allowed opacity-50",
              )}
            >
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  if (v.available) preview(v);
                }}
                className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-subtle text-coffee hover:bg-strong"
                title="试听"
              >
                {loading === v.key ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : playing === v.key ? (
                  <Pause className="size-3.5" />
                ) : (
                  <Play className="size-3.5" />
                )}
              </button>
              <div className="min-w-0">
                <div className="flex items-center gap-1 text-[13px] font-medium text-coffee">
                  {v.name}
                  {active && <Check className="size-3.5 text-coffee" />}
                </div>
                <div className="text-[11px] leading-4 text-muted">{v.available ? v.desc : "未配置 Key"}</div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-[1fr_220px]">
        <div>
          <div className="mb-1 flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
            语气指令
            {!supportsStyle && <span className="text-warning">（当前音色不支持语气指令）</span>}
            {state.style_presets.map((p) => (
              <button
                key={p.label}
                disabled={!supportsStyle}
                onClick={() => {
                  setStyle(p.text);
                  save.mutate({ style: p.text });
                }}
                className={clsx(
                  "rounded-full px-2 py-0.5 text-[11px] disabled:opacity-40",
                  style === p.text ? "bg-coffee text-surface" : "bg-surface text-coffee hover:bg-subtle",
                )}
              >
                {p.label}
              </button>
            ))}
          </div>
          <textarea
            className={clsx(inputCls, "h-16 resize-none text-[13px]")}
            disabled={!supportsStyle}
            placeholder="例如：像街角小店的老板跟熟客随口聊天，语气轻松自然、带点笑意"
            value={style}
            onChange={(e) => {
              setStyle(e.target.value);
              saveLater({ style: e.target.value });
            }}
          />
        </div>
        <div>
          <div className="mb-1 flex justify-between text-[12px] text-muted">
            <span>语速</span>
            <span>{rate === 0 ? "正常" : rate > 0 ? `快 ${rate}` : `慢 ${-rate}`}</span>
          </div>
          <input
            type="range"
            min={-30}
            max={30}
            step={5}
            value={rate}
            className="w-full accent-[var(--color-ai)]"
            onChange={(e) => {
              const v = Number(e.target.value);
              setRate(v);
              saveLater({ speech_rate: v });
            }}
          />
          <div className="mt-1 text-[11px] leading-4 text-muted">修改音色 / 语气 / 语速后，下次合成预览时自动重新配音。</div>
        </div>
      </div>
    </div>
  );
}
