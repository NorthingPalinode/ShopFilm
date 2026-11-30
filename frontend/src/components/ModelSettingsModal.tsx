import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Archive, Check, CheckCircle2, FileJson, KeyRound, Plus, Sparkles, Trash2, Upload, Wifi, XCircle } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "../lib/api";
import type { ModelProfile, ModelSlot } from "../lib/types";
import { Badge, Button, errMsg, inputCls, Label, Modal, Spinner, toast } from "./ui";

const SLOT_META: { slot: ModelSlot; title: string; subtitle: string; defaultType: string; defaultBase: string; placeholderModel: string }[] = [
  {
    slot: "llm",
    title: "1. 文案与识图",
    subtitle: "商品识图、创意方案、分镜脚本与镜头提示词改写（OpenAI 兼容接口）",
    defaultType: "openai_compatible",
    defaultBase: "https://api.siliconflow.cn/v1",
    placeholderModel: "例如 Qwen/Qwen3-VL-32B-Instruct",
  },
  {
    slot: "image",
    title: "2. 分镜首帧生图",
    subtitle: "参考商品实拍图生成风格统一的高清 9:16 分镜首帧",
    defaultType: "ark_image",
    defaultBase: "https://ark.cn-beijing.volces.com/api/plan/v3",
    placeholderModel: "例如 doubao-seedream-5.5",
  },
  {
    slot: "video",
    title: "3. 图生视频",
    subtitle: "基于审核通过的首帧图生成 3–5 秒商业广告视频片段",
    defaultType: "ark_video",
    defaultBase: "https://ark.cn-beijing.volces.com/api/v3",
    placeholderModel: "例如 doubao-seedance-2-5-flash-261115",
  },
  {
    slot: "tts",
    title: "4. 配音与润色",
    subtitle: "参考「开口 Kaikou」去 AI 味口播与音频精修（支持硅基流动 CosyVoice2 / 本地自建 TTS / 声音克隆）",
    defaultType: "siliconflow_tts",
    defaultBase: "https://api.siliconflow.cn/v1",
    placeholderModel: "例如 FunAudioLLM/CosyVoice2-0.5B",
  },
];

const PROVIDER_TYPES: Record<ModelSlot, { value: string; label: string }[]> = {
  llm: [{ value: "openai_compatible", label: "OpenAI 兼容（硅基流动 / 火山方舟 / DeepSeek / 本地等）" }],
  image: [
    { value: "ark_image", label: "火山方舟 Seedream（支持参考图保真）" },
    { value: "openai_image", label: "通用 OpenAI 兼容 /images/generations" },
  ],
  video: [{ value: "ark_video", label: "火山方舟 Seedance（/contents/generations/tasks）" }],
  tts: [
    { value: "siliconflow_tts", label: "硅基流动 TTS（CosyVoice2 / MOSS-TTSD，支持参考音色克隆）" },
    { value: "openai_tts", label: "通用/本地 OpenAI 兼容 /audio/speech（Qwen3-TTS / VoxCPM 等）" },
    { value: "volc_tts", label: "火山引擎豆包语音（AppID + Token）" },
    { value: "edge_tts", label: "Edge TTS（晓晓）" },
  ],
};

function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function ModelSettingsModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [slot, setSlot] = useState<ModelSlot>("llm");
  const [showAdd, setShowAdd] = useState(false);
  const [showJson, setShowJson] = useState(false);
  const [jsonText, setJsonText] = useState("");
  const [testResults, setTestResults] = useState<Record<string, { ok: boolean; message: string }>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const meta = SLOT_META.find((s) => s.slot === slot)!;
  const [form, setForm] = useState({
    label: "",
    provider_label: "",
    provider_type: meta.defaultType,
    base_url: meta.defaultBase,
    api_key: "",
    model: "",
    vlm_model: "",
    voice: "",
    voice_reference_audio: "",
    resolution: "720p",
    supports_last_frame: true,
    appid: "",
    cluster: "volcano_tts",
    kaikou_polish: true,
    activate: true,
  });

  const resetForm = (nextSlot: ModelSlot) => {
    const m = SLOT_META.find((s) => s.slot === nextSlot)!;
    setForm({
      label: "",
      provider_label: "",
      provider_type: m.defaultType,
      base_url: m.defaultBase,
      api_key: "",
      model: "",
      vlm_model: "",
      voice: nextSlot === "tts" ? "FunAudioLLM/CosyVoice2-0.5B:claire" : "",
      voice_reference_audio: "",
      resolution: "720p",
      supports_last_frame: true,
      appid: "",
      cluster: "volcano_tts",
      kaikou_polish: true,
      activate: true,
    });
  };

  const modelsQ = useQuery({ queryKey: ["models"], queryFn: api.models, enabled: open });
  const archiveQ = useQuery({ queryKey: ["archive"], queryFn: api.archive, enabled: open });

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["models"] });
    qc.invalidateQueries({ queryKey: ["providers"] });
    qc.invalidateQueries({ queryKey: ["project"] });
  };

  const activateMut = useMutation({
    mutationFn: ({ s, id }: { s: ModelSlot; id: string }) => api.setActiveModel(s, id),
    onSuccess: () => {
      invalidateAll();
      toast("已切换模型配置（即时生效）", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });

  const addMut = useMutation({
    mutationFn: () => {
      const extra: Record<string, unknown> = {};
      if (slot === "video") {
        extra.resolution = form.resolution;
        extra.supports_last_frame = form.supports_last_frame;
        extra.int_duration = true;
      }
      if (slot === "tts") {
        extra.kaikou_polish = form.kaikou_polish;
        if (form.provider_type === "volc_tts") {
          extra.appid = form.appid.trim();
          extra.cluster = form.cluster.trim() || "volcano_tts";
        }
      }
      return api.upsertCustomModel({
        slot,
        label: form.label.trim() || form.model.trim(),
        provider_label: form.provider_label.trim() || "自定义导入",
        provider_type: form.provider_type,
        base_url: form.base_url.trim(),
        api_key: form.api_key.trim(),
        model: form.model.trim(),
        vlm_model: form.vlm_model.trim(),
        voice: form.voice.trim(),
        voice_reference_audio: form.voice_reference_audio.trim(),
        extra,
        activate: form.activate,
      });
    },
    onSuccess: () => {
      invalidateAll();
      setShowAdd(false);
      resetForm(slot);
      toast("自定义模型已导入并保存", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });

  const delMut = useMutation({
    mutationFn: api.deleteCustomModel,
    onSuccess: () => {
      invalidateAll();
      toast("已删除自定义模型", "info");
    },
    onError: (e) => toast(errMsg(e)),
  });

  const importMut = useMutation({
    mutationFn: (raw: string) => {
      const parsed = JSON.parse(raw);
      const list = Array.isArray(parsed) ? parsed : Array.isArray(parsed.models) ? parsed.models : [parsed];
      return api.importModels(list);
    },
    onSuccess: (r) => {
      invalidateAll();
      setShowJson(false);
      setJsonText("");
      toast(`成功导入 ${r.imported_count} 个自定义模型`, "info");
    },
    onError: (e) => toast(`导入失败：${errMsg(e)}`),
  });

  const runTest = async (p: ModelProfile) => {
    setTestingId(p.id);
    try {
      const res = await api.testModel(p.id);
      setTestResults((prev) => ({ ...prev, [p.id]: res }));
    } catch (e) {
      setTestResults((prev) => ({ ...prev, [p.id]: { ok: false, message: errMsg(e) } }));
    } finally {
      setTestingId(null);
    }
  };

  const list = (modelsQ.data?.slots[slot] ?? []).filter((profile) => !profile.is_mock || (import.meta.env.DEV && slot !== "video"));
  const activeId = modelsQ.data?.active?.[slot];

  return (
    <Modal open={open} onClose={onClose} title="模型中心 · 预设选择与自定义导入">
      {/* 4 Slot Tabs */}
      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {SLOT_META.map((s) => {
          const activeProfile = modelsQ.data?.slots[s.slot].find((profile) =>
            profile.id === modelsQ.data?.active[s.slot] && (!profile.is_mock || (import.meta.env.DEV && s.slot !== "video")),
          );
          return (
            <button
              key={s.slot}
              onClick={() => {
                setSlot(s.slot);
                setShowAdd(false);
                resetForm(s.slot);
              }}
              className={clsx(
                "rounded-xl border px-3 py-2 text-left transition",
                slot === s.slot ? "border-coffee bg-coffee text-subtle shadow-sm" : "border-border-warm bg-canvas/60 text-coffee hover:bg-subtle/70",
              )}
            >
              <div className="text-[13px] font-semibold">{s.title}</div>
              <div className={clsx("mt-0.5 truncate text-[11px]", slot === s.slot ? "text-subtle/80" : "text-muted")}>
                {activeProfile?.display_name ?? activeProfile?.model ?? (modelsQ.isPending ? "加载中…" : "未选择")}
              </div>
            </button>
          );
        })}
      </div>

      {/* Slot Header + Actions */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-[12px] text-muted">{meta.subtitle}</p>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            icon={<FileJson className="size-3.5" />}
            onClick={() => {
              setShowJson((v) => !v);
              setShowAdd(false);
            }}
          >
            JSON 批量导入
          </Button>
          <Button
            size="sm"
            variant="ai"
            icon={<Plus className="size-3.5" />}
            onClick={() => {
              resetForm(slot);
              setShowAdd((v) => !v);
              setShowJson(false);
            }}
          >
            导入自定义模型
          </Button>
        </div>
      </div>

      {/* JSON Batch Import Drawer */}
      {showJson && (
        <div className="mb-4 rounded-xl border border-coffee/25 bg-accent-soft/40 p-4">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold text-coffee">粘贴 JSON 或选择本地 .json 文件导入</span>
            <div className="flex gap-2">
              <input
                ref={fileRef}
                type="file"
                accept=".json,application/json"
                className="hidden"
                onChange={async (e) => {
                  const f = e.target.files?.[0];
                  if (f) setJsonText(await f.text());
                }}
              />
              <Button size="sm" variant="outline" icon={<Upload className="size-3.5" />} onClick={() => fileRef.current?.click()}>
                选择文件
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  setJsonText(
                    JSON.stringify(
                      [
                        {
                          slot: "video",
                          label: "我的火山方舟 Seedance",
                          provider_type: "ark_video",
                          provider_label: "Volcengine Ark",
                          base_url: "https://ark.cn-beijing.volces.com/api/v3",
                          api_key: "填入你的API Key",
                          model: "doubao-seedance-1-5-pro-251215",
                          extra: { resolution: "720p", supports_last_frame: true },
                          activate: true,
                        },
                      ],
                      null,
                      2,
                    ),
                  )
                }
              >
                填入示例模板
              </Button>
            </div>
          </div>
          <textarea
            rows={6}
            className={clsx(inputCls, "font-mono text-xs")}
            placeholder='[{"slot":"llm","label":"...","base_url":"...","api_key":"...","model":"..."}]'
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
          />
          <div className="mt-2 flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setShowJson(false)}>
              取消
            </Button>
            <Button size="sm" variant="ai" loading={importMut.isPending} disabled={!jsonText.trim()} onClick={() => importMut.mutate(jsonText)}>
              确认导入
            </Button>
          </div>
        </div>
      )}

      {/* Custom Model Form */}
      {showAdd && (
        <div className="mb-4 space-y-3 rounded-xl border border-coffee/30 bg-canvas/70 p-4">
          <div className="flex items-center justify-between">
            <span className="text-sm font-semibold text-coffee">向「{meta.title}」导入自定义模型</span>
            <Badge tone="neutral">保存在本地 storage/model_settings.json（不上传仓库）</Badge>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <Label>显示名称</Label>
              <input className={inputCls} placeholder="如：我的方舟 Seedance" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} />
            </div>
            <div>
              <Label>接口协议</Label>
              <select className={inputCls} value={form.provider_type} onChange={(e) => setForm({ ...form, provider_type: e.target.value })}>
                {PROVIDER_TYPES[slot].map((pt) => (
                  <option key={pt.value} value={pt.value}>
                    {pt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <Label>Model ID（必填）</Label>
              <input className={inputCls} placeholder={meta.placeholderModel} value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} />
            </div>
            <div>
              <Label>Base URL</Label>
              <input className={inputCls} placeholder={meta.defaultBase} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
            </div>
            <div>
              <Label>API Key（留空则无需鉴权，如本地模型）</Label>
              <input
                type="password"
                className={inputCls}
                placeholder="sk-... / ark-..."
                value={form.api_key}
                onChange={(e) => setForm({ ...form, api_key: e.target.value })}
              />
            </div>
            <div>
              <Label>服务商名称（展示用）</Label>
              <input className={inputCls} placeholder="如：SiliconFlow / Ark / 本地 Kaikou" value={form.provider_label} onChange={(e) => setForm({ ...form, provider_label: e.target.value })} />
            </div>
            {slot === "llm" && (
              <div className="sm:col-span-2">
                <Label hint={<span className="text-[11px] text-muted">可选：纯文本模型可单独指定识图模型</span>}>视觉多模态 Model ID</Label>
                <input className={inputCls} placeholder="留空默认与主 Model ID 一致" value={form.vlm_model} onChange={(e) => setForm({ ...form, vlm_model: e.target.value })} />
              </div>
            )}
            {slot === "video" && (
              <>
                <div>
                  <Label>分辨率</Label>
                  <select className={inputCls} value={form.resolution} onChange={(e) => setForm({ ...form, resolution: e.target.value })}>
                    <option value="720p">720p（Seedance 最高支持，推荐）</option>
                    <option value="480p">480p（反复试拍）</option>
                  </select>
                </div>
                <label className="flex items-center gap-2 self-end pb-2 text-xs text-coffee">
                  <input type="checkbox" checked={form.supports_last_frame} onChange={(e) => setForm({ ...form, supports_last_frame: e.target.checked })} />
                  支持首尾帧衔接（过程镜头自然过渡到成品杯）
                </label>
              </>
            )}
            {slot === "tts" && (
              <>
                <div>
                  <Label>音色（Voice）</Label>
                  <input className={inputCls} placeholder="如 FunAudioLLM/CosyVoice2-0.5B:claire" value={form.voice} onChange={(e) => setForm({ ...form, voice: e.target.value })} />
                </div>
                <div>
                  <Label hint={<span className="text-[11px] text-muted">参考 Kaikou 声音克隆</span>}>专属克隆音色 URI（可选）</Label>
                  <input
                    className={inputCls}
                    placeholder="如 speech:my-shop-voice:xxxx"
                    value={form.voice_reference_audio}
                    onChange={(e) => setForm({ ...form, voice_reference_audio: e.target.value })}
                  />
                </div>
                {form.provider_type === "volc_tts" && (
                  <div>
                    <Label>豆包 TTS AppID</Label>
                    <input className={inputCls} placeholder="火山语音控制台 AppID" value={form.appid} onChange={(e) => setForm({ ...form, appid: e.target.value })} />
                  </div>
                )}
                <label className="flex items-center gap-2 self-end pb-2 text-xs text-coffee">
                  <input type="checkbox" checked={form.kaikou_polish} onChange={(e) => setForm({ ...form, kaikou_polish: e.target.checked })} />
                  启用 Kaikou 风格人声精修（去静音 + 响度拉平 + 轻压缩）
                </label>
              </>
            )}
          </div>
          <div className="flex items-center justify-between pt-1">
            <label className="flex items-center gap-2 text-xs text-coffee">
              <input type="checkbox" checked={form.activate} onChange={(e) => setForm({ ...form, activate: e.target.checked })} />
              保存后立即启用为当前模型
            </label>
            <div className="flex gap-2">
              <Button size="sm" variant="ghost" onClick={() => setShowAdd(false)}>
                取消
              </Button>
              <Button size="sm" variant="primary" loading={addMut.isPending} disabled={!form.model.trim()} onClick={() => addMut.mutate()}>
                保存导入
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Profile List */}
      {modelsQ.isLoading ? (
        <div className="flex justify-center py-10 text-muted">
          <Spinner />
        </div>
      ) : (
        <div className="space-y-2">
          {list.map((p) => {
            const isActive = p.id === activeId;
            const tr = testResults[p.id];
            return (
              <div
                key={p.id}
                className={clsx(
                  "rounded-xl border p-3.5 transition",
                  isActive ? "border-coffee bg-canvas/80 shadow-sm" : "border-border-warm bg-surface hover:border-strong",
                )}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <button
                    className="min-w-0 flex-1 text-left"
                    onClick={() => {
                      if (!isActive) activateMut.mutate({ s: slot, id: p.id });
                    }}
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        className={clsx(
                          "flex size-4 shrink-0 items-center justify-center rounded-full border",
                          isActive ? "border-coffee bg-coffee text-subtle" : "border-muted/50",
                        )}
                      >
                        {isActive && <Check className="size-2.5" />}
                      </span>
                      <span className="text-sm font-semibold text-coffee">{p.label}</span>
                      {p.is_preset ? <Badge tone="neutral">预设</Badge> : <Badge tone="ai">自定义</Badge>}
                      {import.meta.env.DEV && p.is_mock && <Badge tone="mock">MOCK</Badge>}
                      {!p.is_mock && p.provider_type !== "edge_tts" && (
                        p.has_api_key ? (
                          <Badge tone="ok">
                            <KeyRound className="size-2.5" /> 已配置
                          </Badge>
                        ) : (
                          <Badge tone="warn">未配 Key</Badge>
                        )
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 pl-6 text-[12px] text-muted">
                      <code className="rounded bg-subtle/70 px-1.5 py-0.5 text-[11px] text-secondary">{p.display_name ?? p.model}</code>
                      {p.voice && <span className="text-[11px]">音色：{p.voice}</span>}
                      {p.description && <span>{p.description}</span>}
                    </div>
                  </button>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      icon={<Wifi className="size-3.5" />}
                      loading={testingId === p.id}
                      onClick={() => runTest(p)}
                    >
                      测试
                    </Button>
                    {!p.is_preset && (
                      <Button
                        size="sm"
                        variant="danger"
                        icon={<Trash2 className="size-3.5" />}
                        onClick={() => {
                          if (window.confirm(`删除自定义模型「${p.label}」？`)) delMut.mutate(p.id);
                        }}
                      >
                        删除
                      </Button>
                    )}
                  </div>
                </div>
                {tr && (
                  <div
                    className={clsx(
                      "mt-2 flex items-start gap-1.5 rounded-lg px-2.5 py-1.5 text-[12px]",
                      tr.ok ? "bg-green-50 text-success" : "bg-red-50 text-danger",
                    )}
                  >
                    {tr.ok ? <CheckCircle2 className="mt-0.5 size-3.5 shrink-0" /> : <XCircle className="mt-0.5 size-3.5 shrink-0" />}
                    <span className="break-all">{tr.message}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Permanent Generation Archive Status Bar */}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-warm bg-canvas/60 px-3.5 py-2.5 text-[12px] text-secondary">
        <div className="flex items-center gap-2">
          <Archive className="size-4 text-coffee" />
          <span className="font-medium text-coffee">所有模型生成物永久归档</span>
          <span className="text-muted">（每次 LLM / 生图 / 视频 / 配音 / 导出均自动落盘，绝不覆盖丢失）</span>
        </div>
        {archiveQ.data && (
          <div className="flex items-center gap-2 text-[11px] text-muted">
            <Sparkles className="size-3 text-coffee" />
            <span>
              已归档 <strong className="text-coffee">{archiveQ.data.total_files}</strong> 份（{fmtBytes(archiveQ.data.total_bytes)}）
            </span>
          </div>
        )}
      </div>
    </Modal>
  );
}
