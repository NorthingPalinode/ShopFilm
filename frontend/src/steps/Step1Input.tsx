import { aspectLabel, DEFAULT_ASPECT_RATIO, GOALS } from "../lib/production";
import { AspectRatioControl } from "../components/AspectRatioControl";
import { DirectorProgress } from "../components/DirectorProgress";
import { ProfileMenu, ShotCountMenu } from "../components/ProductionControls";
import clsx from "clsx";
import { ArrowRight, ImagePlus, Lock, ShieldCheck, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, Label, inputCls } from "../components/ui";
import { api } from "../lib/api";
import { useProjectAction } from "../lib/hooks";
import type { FieldSource, ProjectState } from "../lib/types";

const SOURCE: Record<FieldSource, { text: string; tone: "ok" | "ai" | "warn" | "bad" | "brew" }> = {
  user_text: { text: "来自你的原话", tone: "ok" },
  user_form: { text: "来自手动填写", tone: "ok" },
  image: { text: "AI 识别自图片", tone: "ai" },
  inferred: { text: "AI 推测，请确认", tone: "warn" },
  missing: { text: "没找到，请补充", tone: "bad" },
  user_edit: { text: "你已修改", tone: "brew" },
};

function SourceTag({ s }: { s?: FieldSource }) {
  if (!s || !Object.hasOwn(SOURCE, s)) return null;
  const m = SOURCE[s];
  return <Badge tone={m.tone}>{m.text}</Badge>;
}

type Draft = {
  shop_name: string;
  name: string;
  category: string;
  price_text: string;
  promo_text: string;
  selling_points: string;
  ingredients: string;
  visual_features: string;
};

const toDraft = (b: ProjectState["brief"]): Draft => ({
  shop_name: b.shop_name,
  name: b.name,
  category: b.category,
  price_text: b.price_text,
  promo_text: b.promo_text,
  selling_points: b.selling_points.join("、"),
  ingredients: b.ingredients.join("、"),
  visual_features: b.visual_features,
});

const splitList = (s: string) =>
  s
    .split(/[、,，;；\n]/)
    .map((x) => x.trim())
    .filter(Boolean);

export default function Step1Input({ data, onNext }: { data: ProjectState; onNext: () => void }) {
  const id = data.project.id;
  const b = data.brief;
  const [prompt, setPrompt] = useState(b.raw_prompt);
  const [draft, setDraft] = useState<Draft>(toDraft(b));
  const fileRef = useRef<HTMLInputElement>(null);
  const briefKey = `${b.version}-${b.name}-${b.price_text}-${b.is_locked}`;
  useEffect(() => setDraft(toDraft(b)), [briefKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const upload = useProjectAction(id, (files: File[]) => api.upload(id, files));
  const delImg = useProjectAction(id, (aid: string) => api.deleteImage(id, aid));
  const patch = useProjectAction(id, (body: Record<string, string | number>) => api.patchProject(id, body));
  const analyze = useProjectAction(id, () => api.analyze(id, prompt));
  const lock = useProjectAction(id, () =>
    api.putBrief(id, {
      ...draft,
      selling_points: splitList(draft.selling_points),
      ingredients: splitList(draft.ingredients),
      lock: true,
    }),
  );

  const analyzed = !!b.name;
  const dirty = analyzed && JSON.stringify(draft) !== JSON.stringify(toDraft(b));
  const src = b.field_sources;
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => setDraft((d) => ({ ...d, [k]: e.target.value }));

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_1.1fr]">
      {/* ---------------- left: input */}
      <Card className="p-6">
        <h2 className="studio-panel-title text-xl font-bold text-coffee">告诉导演你要宣传什么</h2>
        <p className="mt-1 text-[13px] text-muted">传几张商品照片，再用一句大白话说出你的想法就够了。</p>

        <div className="mt-6">
          <Label hint={<span className="text-[12px] text-muted">{data.images.length}/3 张</span>}>商品照片</Label>
          <div className="grid grid-cols-3 gap-3">
            {data.images.map((img) => (
              <div key={img.id} className="group relative aspect-[3/4] overflow-hidden rounded-xl bg-subtle">
                <img src={img.url} className="size-full object-cover" alt="" />
                <button
                  className="absolute right-1.5 top-1.5 rounded-full bg-black/50 p-1 text-surface opacity-0 transition group-hover:opacity-100"
                  onClick={() => delImg.mutate(img.id)}
                >
                  <X className="size-3.5" />
                </button>
              </div>
            ))}
            {data.images.length < 3 && (
              <button
                onClick={() => fileRef.current?.click()}
                className="flex aspect-[3/4] flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-strong text-muted transition hover:border-coffee hover:text-coffee"
              >
                <ImagePlus className="size-6" />
                <span className="text-[12px]">{upload.isPending ? "上传中…" : "上传照片"}</span>
              </button>
            )}
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            multiple
            hidden
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []).slice(0, 3 - data.images.length);
              if (files.length) upload.mutate(files);
              e.target.value = "";
            }}
          />
        </div>

        <div className="mt-6">
          <Label>一句话需求</Label>
          <textarea
            className={clsx(inputCls, "min-h-24 resize-none leading-relaxed")}
            value={prompt}
            placeholder="例：刚上新桂花燕麦拿铁，22 元，新品第二杯半价，想吸引大学生来打卡"
            onChange={(e) => setPrompt(e.target.value)}
          />
          <p className="mt-1.5 text-[12px] text-muted">价格和优惠只会从这句话里提取，AI 不会根据图片猜价格。</p>
        </div>

        <div className="mt-5">
          <Label>宣传目标</Label>
          <Seg value={data.project.campaign_goal} options={GOALS.map(([key, label]) => [key, label])} onChange={(v) => patch.mutate({ campaign_goal: v })} />
        </div>
        <div className="mt-5">
          <Label>视频画幅</Label>
          {data.project.aspect_ratio_locked ? (
            <p className="text-sm text-muted">{aspectLabel(data.project.aspect_ratio)} · 已锁定，复用作品后可切换</p>
          ) : (
            <AspectRatioControl value={data.project.aspect_ratio ?? DEFAULT_ASPECT_RATIO} disabled={patch.isPending}
              onChange={(aspect_ratio) => patch.mutate({ aspect_ratio })} />
          )}
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-2">
          <ShotCountMenu count={data.project.target_shot_count} durations={data.project.production.duration_options} choose={(target_shot_count) => patch.mutate({ target_shot_count })} />
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <ProfileMenu slot="llm" />
            <Button variant="ai" icon={<Sparkles className="size-4" />} loading={analyze.isPending} disabled={!prompt.trim()} onClick={() => analyze.mutate(undefined)}>
              {analyzed ? "重新识别并填表" : "AI 识别并自动填表"}
            </Button>
          </div>
        </div>
      </Card>

      {/* ---------------- right: product lock */}
      <Card className={clsx("p-6 transition", analyzed ? "bg-surface" : "bg-surface/60")}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="studio-panel-title flex items-center gap-2 text-xl font-bold text-coffee">
              <ShieldCheck className="size-5 text-coffee" /> 商品事实锁 Product Lock
            </h2>
            <p className="mt-1 text-[13px] leading-relaxed text-muted">
              锁定后，AI 写文案只能引用这些信息；价格、商品名、优惠会用高清贴片精准呈现，不交给视频模型画。
            </p>
          </div>
          {b.is_locked && !dirty && (
            <Badge tone="ok" className="mt-1">
              <Lock className="size-3" /> 已锁定 v{b.version}
            </Badge>
          )}
        </div>

        {analyze.isPending ? (
          <DirectorProgress
            className="mt-5"
            title="AI 正在看你的商品照片"
            estimate={15}
            stages={["识别杯型、颜色分层与装饰", "从你的一句话里提取价格与优惠（只认原话，不编造）", "整理卖点与配料", "生成可核对的商品事实表"]}
          />
        ) : !analyzed ? (
          <div className="mt-8 rounded-xl border border-dashed border-strong p-10 text-center text-sm text-muted">
            点击左侧「AI 识别并自动填表」，这里会出现识别结果，每一项都会标明来源。
          </div>
        ) : (
          <div className="mt-5 space-y-4 rounded-2xl bg-subtle/50 p-5">
            <div className="grid grid-cols-2 gap-4">
              <Field label="商品名称" s={src.name}>
                <input className={inputCls} value={draft.name} onChange={set("name")} />
              </Field>
              <Field label="店铺名称" s={src.shop_name}>
                <input className={inputCls} value={draft.shop_name} onChange={set("shop_name")} placeholder="可选" />
              </Field>
              <Field label="价格" s={src.price_text}>
                <input className={inputCls} value={draft.price_text} onChange={set("price_text")} placeholder="如：22 元" />
              </Field>
              <Field label="优惠活动" s={src.promo_text}>
                <input className={inputCls} value={draft.promo_text} onChange={set("promo_text")} placeholder="如：新品第二杯半价" />
              </Field>
            </div>
            <Field label="核心卖点（用顿号分隔）" s={src.selling_points}>
              <input className={inputCls} value={draft.selling_points} onChange={set("selling_points")} />
            </Field>
            <div className="grid grid-cols-2 gap-4">
              <Field label="品类" s={src.category}>
                <input className={inputCls} value={draft.category} onChange={set("category")} />
              </Field>
              <Field label="配料" s={src.ingredients}>
                <input className={inputCls} value={draft.ingredients} onChange={set("ingredients")} />
              </Field>
            </div>
            <Field label="外观特征（用于保持画面里商品一致）" s={src.visual_features}>
              <textarea className={clsx(inputCls, "min-h-16 resize-none")} value={draft.visual_features} onChange={set("visual_features")} />
            </Field>
          </div>
        )}

        {analyzed && (
          <div className="mt-5 flex items-center justify-end gap-3">
            {!draft.price_text.trim() && <span className="text-[12px] text-warning">没有价格也能继续，但成片里不会出现价格</span>}
            {b.is_locked && !dirty ? (
              <Button size="lg" icon={<ArrowRight className="size-4" />} onClick={onNext}>
                下一步：选创意
              </Button>
            ) : (
              <Button size="lg" icon={<Lock className="size-4" />} loading={lock.isPending} onClick={() => lock.mutate(undefined, { onSuccess: onNext })}>
                {b.is_locked ? "保存并重新锁定" : "确认无误，锁定商品事实"}
              </Button>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}

function Field({ label, s, children }: { label: string; s?: FieldSource; children: React.ReactNode }) {
  return (
    <div>
      <Label hint={<SourceTag s={s} />}>{label}</Label>
      {children}
    </div>
  );
}

function Seg({ value, options, onChange }: { value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <div className="flex rounded-xl border border-border-warm bg-canvas p-1">
      {options.map(([v, l]) => (
        <button
          key={v}
          onClick={() => onChange(v)}
          className={clsx("flex-1 rounded-lg py-1.5 text-[13px] transition", value === v ? "bg-surface font-medium text-coffee shadow-sm" : "text-muted")}
        >
          {l}
        </button>
      ))}
    </div>
  );
}
