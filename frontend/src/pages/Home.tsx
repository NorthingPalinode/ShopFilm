import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ArrowDown, ArrowUpRight, Clapperboard, Film, ImagePlus, Info, MicOff, Play, SlidersHorizontal, WandSparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { DemoReplay } from "../components/DemoReplay";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { ShotCountMenu, useVideoChoices, VideoMenu, VoiceMenu, type VideoChoice } from "../components/ProductionControls";
import { TemplatePreviewDialog } from "../components/TemplatePreview";
import { Button, Card, Spinner, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";
import { GOALS, goalLabel, timeRange } from "../lib/production";
import type { FilmTemplate } from "../lib/types";

const EXTRA_PLACEHOLDER = "选填：上述之外的想法，例如想突出午后阳光氛围、适合附近上班族/学生党打卡…";
const FILTERS = [["", "全部"], ["new_launch", "新品"], ["promotion", "促销"], ["seasonal", "节日"], ["visit", "探店"], ["opening", "开业"]];

const CATEGORIES = ["饮品", "咖啡", "甜品烘焙", "餐食轻食", "好物零售"] as const;

type PromoKey = "none" | "second_half" | "buy1get1" | "flash_sale" | "spend_save" | "custom";
const PROMO_OPTIONS: { key: PromoKey; label: string; value?: string; customPlaceholder?: string }[] = [
  { key: "none", label: "无促销", value: "" },
  { key: "second_half", label: "新品第二杯半价", value: "新品第二杯半价" },
  { key: "buy1get1", label: "买一送一", value: "买一送一" },
  { key: "flash_sale", label: "限时特价", customPlaceholder: "填写具体特价，例如：限时特价 19 元 / 开业 8 折" },
  { key: "spend_save", label: "满减优惠", customPlaceholder: "填写具体满减，例如：满 30 减 5" },
  { key: "custom", label: "自定义促销", customPlaceholder: "填写你的真实活动，例如：第二杯 9.9 元" },
];

const SELLING_PRESETS: Record<string, string[]> = {
  饮品: ["现刷现做", "自然分层", "冰爽解腻", "鲜果现切", "低糖清爽", "真材实料"],
  咖啡: ["现磨现萃", "香醇顺滑", "午后提神", "低糖不腻", "自然分层", "拿铁拉花"],
  甜品烘焙: ["每日现烤", "外酥里嫩", "低糖不腻", "动物奶油", "真材实料", "下午茶绝配"],
  餐食轻食: ["现点现做", "热气腾腾", "鲜嫩多汁", "分量实在", "营养均衡", "清爽不腻"],
  好物零售: ["质感出众", "细节精致", "日常百搭", "送礼体面", "高性价比", "现货直发"],
};

function normalizePriceNumber(raw: string): string {
  const m = raw.replace(/[^\d.]/g, "").match(/\d+(?:\.\d{0,2})?/);
  return m ? m[0] : "";
}

export default function Home() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const templateId = params.get("template");
  const reuseId = params.get("reuse");
  const [director, setDirector] = useState(false);

  // Structured required fields + optional extra prompt
  const [productName, setProductName] = useState("");
  const [category, setCategory] = useState<string>("饮品");
  const [price, setPrice] = useState("");
  const [promoKey, setPromoKey] = useState<PromoKey>("none");
  const [customPromo, setCustomPromo] = useState("");
  const [sellingPoints, setSellingPoints] = useState<string[]>([]);
  const [extraPrompt, setExtraPrompt] = useState("");
  const [attempted, setAttempted] = useState(false);

  const [photos, setPhotos] = useState<File[]>([]);
  const [photoUrls, setPhotoUrls] = useState<string[]>([]);
  const [coverIndex, setCoverIndex] = useState(0);
  const [goal, setGoal] = useState<string | null>(null);
  const [count, setCount] = useState<number | null>(null);
  const [voice, setVoice] = useState<string | null | undefined>();
  const [soundOnly, setSoundOnly] = useState<boolean>();
  const [video, setVideo] = useState<VideoChoice>();
  const [filter, setFilter] = useState("");
  const [openTemplate, setOpenTemplate] = useState<FilmTemplate | null>(null);
  const [about, setAbout] = useState(false);
  const [modelsOpen, setModelsOpen] = useState(false);
  const [replay, setReplay] = useState(false);
  const [failedProject, setFailedProject] = useState<string>();
  const upload = useRef<HTMLInputElement>(null);
  const replace = useRef<HTMLInputElement>(null);
  const photoPickerBtn = useRef<HTMLButtonElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const priceInput = useRef<HTMLInputElement>(null);
  const promoInput = useRef<HTMLInputElement>(null);
  const catalogTitle = useRef<HTMLHeadingElement>(null);
  const hydratedReuse = useRef<string | null>(null);

  useEffect(() => {
    const urls = photos.map((file) => URL.createObjectURL(file));
    setPhotoUrls(urls);
    return () => urls.forEach(URL.revokeObjectURL);
  }, [photos]);

  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const reuse = useQuery({ queryKey: ["project", reuseId], queryFn: () => api.getProject(reuseId!), enabled: !!reuseId });
  const modelChoices = useVideoChoices();
  const inherited = reuse.data?.project;

  // Hydrate structured fields once when reusing a project
  useEffect(() => {
    if (!reuseId || !reuse.data?.brief || hydratedReuse.current === reuseId) return;
    hydratedReuse.current = reuseId;
    const b = reuse.data.brief;
    if (b.name) setProductName(b.name);
    if (b.category && CATEGORIES.includes(b.category as (typeof CATEGORIES)[number])) setCategory(b.category);
    const num = normalizePriceNumber(b.price_text || "");
    if (num) setPrice(num);
    const pr = (b.promo_text || "").trim();
    if (!pr) {
      setPromoKey("none");
      setCustomPromo("");
    } else if (pr === "新品第二杯半价") {
      setPromoKey("second_half");
    } else if (pr === "买一送一") {
      setPromoKey("buy1get1");
    } else {
      setPromoKey("custom");
      setCustomPromo(pr);
    }
    if (b.selling_points?.length) setSellingPoints(b.selling_points.slice(0, 3));
  }, [reuseId, reuse.data]);

  const activeTemplateId = templateId ?? inherited?.template_id;
  const template = templates.data?.find((item) => item.id === activeTemplateId);
  const recommendation = templates.data?.find((item) => !item.mine);
  const visibleTemplate = activeTemplateId ? template : recommendation;
  const [previewName, ...previewStyle] = visibleTemplate?.title.split(" · ") ?? [];
  const goalValue = goal ?? (templateId ? template?.goal : inherited?.campaign_goal) ?? "new_launch";
  const soundOnlyValue = !director && (soundOnly ?? inherited?.sound_only ?? false);
  const nativeAudioValue = true;
  const countValue = soundOnlyValue ? 4 : (count ?? (templateId ? template?.shot_count : inherited?.target_shot_count ?? template?.shot_count) ?? 4);
  const recommendedVoice = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const templateVoice = recommendedVoice.data?.voices.find((item) => item.available && item.key === template?.voice_key)?.key;
  const voiceValue = voice === undefined ? (templateId ? templateVoice : inherited?.voice_key ?? templateVoice) ?? null : voice;
  const preferredModel = video?.profileId ?? inherited?.video_profile_id;
  const preferredResolution = (video?.resolution ?? inherited?.video_resolution)?.toLowerCase();
  const videoValue = modelChoices.data?.choices.find((item) => item.available && item.profileId === preferredModel
    && (preferredResolution ? item.resolution === preferredResolution : item.preferred)) ?? modelChoices.data?.active;
  const estimate = useQuery({
    queryKey: ["estimate", countValue, videoValue?.profileId, videoValue?.resolution],
    queryFn: () => api.estimate(countValue, videoValue?.profileId, videoValue?.resolution),
    enabled: !!videoValue,
    placeholderData: keepPreviousData,
  });
  const durations = estimate.data?.duration_options;
  const duration = soundOnlyValue ? 15 : durations?.[countValue];
  const currentEstimate = videoValue && !estimate.isPlaceholderData ? estimate.data : undefined;
  const needsVideoModel = modelChoices.isSuccess && !videoValue;
  const preparingTemplate = Boolean(activeTemplateId) && !template;
  const waitForReuse = Boolean(reuseId) && reuse.isPending;

  const activePromoOpt = PROMO_OPTIONS.find((item) => item.key === promoKey) ?? PROMO_OPTIONS[0];
  const needsCustomPromo = Boolean(activePromoOpt.customPlaceholder);
  const promoText = needsCustomPromo ? customPromo.trim() : (activePromoOpt.value ?? "");
  const cleanName = productName.trim();
  const cleanPrice = normalizePriceNumber(price);
  const hasPhoto = photos.length > 0 || Boolean(reuseId && reuse.data?.images?.length);

  const missingPhoto = !hasPhoto;
  const missingName = !cleanName;
  const missingPrice = !cleanPrice;
  const missingPromo = needsCustomPromo && !promoText;

  const missingItems: string[] = [];
  if (missingPhoto) missingItems.push("上传商品照片");
  if (missingName) missingItems.push("填写商品名称");
  if (missingPrice) missingItems.push("填写售价");
  if (missingPromo) missingItems.push(`填写${activePromoOpt.label}内容`);
  const formReady = missingItems.length === 0;
  const hardDisabled = preparingTemplate || waitForReuse || (!director && !currentEstimate);

  function composeRawPrompt(): string {
    const parts: string[] = [];
    if (cleanName) parts.push(`${cleanName}（${category}）`);
    if (cleanPrice) parts.push(`${cleanPrice} 元`);
    if (promoText) parts.push(promoText);
    if (sellingPoints.length) parts.push(`核心卖点：${sellingPoints.join("、")}`);
    if (extraPrompt.trim()) parts.push(extraPrompt.trim());
    return parts.join("，");
  }

  function toggleSellingPoint(tag: string) {
    setSellingPoints((prev) => {
      if (prev.includes(tag)) return prev.filter((item) => item !== tag);
      if (prev.length >= 3) {
        toast("最多勾选 3 个核心卖点", "info");
        return prev;
      }
      return [...prev, tag];
    });
  }

  function selectPromo(key: PromoKey) {
    setPromoKey(key);
    if (key !== "none" && goal === null) {
      setGoal("promotion");
    }
    const nextOpt = PROMO_OPTIONS.find((item) => item.key === key);
    if (nextOpt?.customPlaceholder) {
      window.setTimeout(() => promoInput.current?.focus(), 0);
    }
  }

  function handleSubmit() {
    if (!formReady) {
      setAttempted(true);
      toast(`请先完成必填项：${missingItems.join("、")}`);
      if (missingPhoto) photoPickerBtn.current?.focus();
      else if (missingName) nameInput.current?.focus();
      else if (missingPrice) priceInput.current?.focus();
      else if (missingPromo) promoInput.current?.focus();
      return;
    }
    start.mutate(false);
  }

  const start = useMutation({
    mutationFn: async (demo: boolean) => {
      setFailedProject(undefined);
      const rawPrompt = composeRawPrompt();
      const priceText = cleanPrice ? `${cleanPrice} 元` : "";
      const settings = {
        raw_prompt: rawPrompt,
        product_name: cleanName || undefined,
        category,
        price_text: priceText || undefined,
        promo_text: promoText,
        selling_points: sellingPoints.length ? sellingPoints : undefined,
        campaign_goal: goalValue,
        target_shot_count: countValue,
        template_id: template?.id ?? null,
        voice_key: soundOnlyValue ? null : voiceValue,
        sound_only: soundOnlyValue,
        use_native_audio: nativeAudioValue,
        video_profile_id: videoValue?.profileId,
        video_resolution: videoValue?.resolution,
      };
      let id = reuseId;
      try {
        if (demo) {
          ({ id } = await api.createDemo());
          await api.patchProject(id, {
            campaign_goal: goalValue,
            target_shot_count: countValue,
            template_id: template?.id ?? templates.data?.[0]?.id ?? null,
            voice_key: soundOnlyValue ? null : voiceValue,
            sound_only: soundOnlyValue,
            use_native_audio: nativeAudioValue,
            video_profile_id: videoValue?.profileId,
            video_resolution: videoValue?.resolution,
          });
        } else if (id) {
          await api.patchProject(id, {
            campaign_goal: goalValue,
            target_shot_count: countValue,
            template_id: template?.id ?? null,
            voice_key: soundOnlyValue ? null : voiceValue,
            sound_only: soundOnlyValue,
            use_native_audio: nativeAudioValue,
            video_profile_id: videoValue?.profileId,
            video_resolution: videoValue?.resolution,
          });
          if (photos.length) {
            const data = await api.getProject(id);
            for (const image of data.images) await api.deleteImage(id, image.id);
            await api.upload(id, photos);
          }
          await api.analyze(id, rawPrompt);
          await api.putBrief(id, {
            name: cleanName,
            category,
            price_text: priceText,
            promo_text: promoText,
            ...(sellingPoints.length ? { selling_points: sellingPoints } : {}),
            lock: !director,
          });
        } else {
          ({ id } = await api.createProject(settings));
          if (photos.length) await api.upload(id, photos);
          if (director && rawPrompt) await api.analyze(id, rawPrompt);
        }
        if (!director || demo) {
          await api.autopilot(id);
        }
        return { id, quick: !director || demo };
      } catch (error) {
        if (id) setFailedProject(id);
        throw error;
      }
    },
    onSuccess: ({ id, quick }) => {
      void client.invalidateQueries({ queryKey: ["projects"] });
      void client.invalidateQueries({ queryKey: ["project", id] });
      navigate(quick ? `/film/${id}` : `/p/${id}?step=1`);
    },
    onError: (error) => toast(errMsg(error)),
  });

  function receive(files: FileList | null, replacing: boolean) {
    const selected = Array.from(files ?? []);
    if (!selected.length) return;
    if (replacing) {
      setPhotos((current) => current.map((file, index) => index === coverIndex ? selected[0] : file));
    } else {
      setPhotos((current) => [...current, ...selected].slice(0, 3));
    }
  }

  function useTemplate(next?: FilmTemplate) {
    const search = new URLSearchParams(params);
    if (next) search.set("template", next.id);
    else search.delete("template");
    if (next?.id !== template?.id) {
      setGoal(null);
      setCount(null);
      setVoice(undefined);
    }
    setOpenTemplate(null);
    setParams(search, { replace: true });
    nameInput.current?.focus();
  }

  const showMissingWarn = attempted && !start.isPending && !waitForReuse && !preparingTemplate && !formReady;
  const startHint = start.isPending
    ? photos.length ? "正在保存商品信息与照片…" : "正在准备项目…"
    : waitForReuse || (preparingTemplate && templates.isPending) ? "正在载入创作设置…"
    : preparingTemplate ? "请重新选择模板"
    : showMissingWarn ? `还需：${missingItems.join(" · ")}`
    : director ? "进入导演台逐步确认与精修"
    : needsVideoModel ? "请先配置视频模型"
    : currentEstimate ? `预计 ${timeRange(currentEstimate.min_seconds, currentEstimate.max_seconds)}`
    : estimate.isError || modelChoices.isError ? "出片设置加载失败"
    : "正在估算出片时间…";
  const showModelSetup = !director && needsVideoModel && !start.isPending && !waitForReuse && !preparingTemplate && !showMissingWarn;

  const presetPoints = SELLING_PRESETS[category] ?? SELLING_PRESETS["饮品"];

  return (
    <main className="app-width pb-18">
      <header className="page-head studio-intro">
        <h1>开始一条新短片</h1>
        <p>上传商品照片，填好商品名称、售价与促销模式，补充需求按需选填即可出片。</p>
      </header>
      <div className="studio-home">
        <Card className="composer">
          <div className="composer-tabs" aria-label="创作模式">
            <button aria-pressed={!director} onClick={() => setDirector(false)}><WandSparkles className="size-4" /> 快速出片</button>
            <button aria-pressed={director} onClick={() => setDirector(true)}><Clapperboard className="size-4" /> 导演模式</button>
          </div>
          <div className="composer-body">
            <div className="composer-media">
              <div className="composer-label">
                <span className="composer-label-title">商品照片<em className="req-star" aria-label="必填">*</em></span>
                <span aria-live="polite">{photos.length} / 3</span>
              </div>
              <input ref={upload} type="file" accept="image/*" multiple hidden onChange={(e) => { receive(e.currentTarget.files, false); e.currentTarget.value = ""; }} />
              <input ref={replace} type="file" accept="image/*" hidden onChange={(e) => { receive(e.currentTarget.files, true); e.currentTarget.value = ""; }} />
              {photoUrls.length ? <div className="composer-photo-workspace">
                <figure className="composer-photo">
                  <img src={photoUrls[coverIndex] ?? photoUrls[0]} alt={`商品照片 ${coverIndex + 1}`} />
                </figure>
                <div className="composer-photo-tools">
                  <div className="photo-actions">
                    {photos.length < 3 && <button onClick={() => upload.current?.click()}>加一张</button>}
                    <button onClick={() => replace.current?.click()}>更换</button>
                    <button aria-label="移除当前照片" onClick={() => { setPhotos((current) => current.filter((_, i) => i !== coverIndex)); setCoverIndex(0); }}><X className="size-4" /></button>
                  </div>
                  {photoUrls.length > 1 && <div className="photo-thumbnails">{photoUrls.map((url, i) => <button key={url} aria-label={`查看第 ${i + 1} 张照片`} aria-pressed={i === coverIndex} onClick={() => setCoverIndex(i)}><img src={url} alt="" /></button>)}</div>}
                </div>
              </div> : (
                <button
                  ref={photoPickerBtn}
                  type="button"
                  className={attempted && missingPhoto ? "composer-picker is-invalid" : "composer-picker"}
                  onClick={() => upload.current?.click()}
                >
                  <ImagePlus className="size-8" />
                  <span>上传商品照片</span>
                  <small>必填 · 最多 3 张，建议竖拍原图</small>
                </button>
              )}
            </div>

            <div className="composer-fields">
              {/* Required structured fill-in-the-blanks */}
              <div className="composer-form-grid">
                <div>
                  <label htmlFor="product-name" className="composer-label">
                    <span className="composer-label-title">商品 / 饮品名称<em className="req-star" aria-label="必填">*</em></span>
                  </label>
                  <input
                    id="product-name"
                    ref={nameInput}
                    className={attempted && missingName ? "composer-input is-invalid" : "composer-input"}
                    placeholder="例如：冰抹茶拿铁"
                    value={productName}
                    onChange={(e) => setProductName(e.target.value)}
                  />
                </div>
                <div>
                  <label htmlFor="product-price" className="composer-label">
                    <span className="composer-label-title">售价<em className="req-star" aria-label="必填">*</em></span>
                  </label>
                  <div className={attempted && missingPrice ? "composer-price-box is-invalid" : "composer-price-box"}>
                    <span className="composer-price-unit">¥</span>
                    <input
                      id="product-price"
                      ref={priceInput}
                      inputMode="decimal"
                      placeholder="22"
                      value={price}
                      onChange={(e) => setPrice(normalizePriceNumber(e.target.value))}
                    />
                    <span className="composer-price-unit">元</span>
                  </div>
                </div>
              </div>

              {/* Required Category Choice */}
              <div className="composer-field-row">
                <div className="composer-label">
                  <span className="composer-label-title">商品品类<em className="req-star" aria-label="必填">*</em></span>
                </div>
                <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="商品品类">
                  {CATEGORIES.map((cat) => (
                    <button
                      type="button"
                      key={cat}
                      className="choice-chip"
                      aria-pressed={category === cat}
                      onClick={() => {
                        setCategory(cat);
                        setSellingPoints([]);
                      }}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              </div>

              {/* Required Promo Mode Choice — fixed-height detail slot prevents any layout jump */}
              <div className="composer-field-row">
                <div className="composer-label">
                  <span className="composer-label-title">促销模式<em className="req-star" aria-label="必填">*</em></span>
                </div>
                <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="促销模式">
                  {PROMO_OPTIONS.map((opt) => (
                    <button
                      type="button"
                      key={opt.key}
                      className="choice-chip"
                      aria-pressed={promoKey === opt.key}
                      onClick={() => selectPromo(opt.key)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
                <input
                  ref={promoInput}
                  className={
                    needsCustomPromo
                      ? (attempted && missingPromo ? "composer-input mt-2 is-invalid" : "composer-input mt-2")
                      : "composer-input composer-input-locked mt-2"
                  }
                  disabled={!needsCustomPromo}
                  placeholder={
                    needsCustomPromo
                      ? activePromoOpt.customPlaceholder
                      : (promoKey === "none" ? "当前选择无促销，短片不展示优惠标签" : `当前促销文案：${activePromoOpt.value}`)
                  }
                  value={needsCustomPromo ? customPromo : (activePromoOpt.value ?? "")}
                  onChange={(e) => setCustomPromo(e.target.value)}
                />
              </div>

              {/* Goal + Quick Selling Points */}
              <div className="composer-field-row">
                <div className="composer-label">
                  <span className="composer-label-title">宣传目标</span>
                </div>
                <div className="flex flex-wrap gap-1" aria-label="宣传目标">
                  {GOALS.map(([key, label]) => (
                    <button type="button" className="goal-chip" aria-pressed={key === goalValue} key={key} onClick={() => setGoal(key)}>
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="composer-field-row">
                <div className="composer-label">
                  <span className="composer-label-title">核心卖点</span>
                  <span>选填 · 最多 3 项</span>
                </div>
                <div className="flex flex-wrap gap-1.5" aria-label="核心卖点">
                  {presetPoints.map((pt) => (
                    <button
                      type="button"
                      key={pt}
                      className="choice-chip choice-chip-soft"
                      aria-pressed={sellingPoints.includes(pt)}
                      onClick={() => toggleSellingPoint(pt)}
                    >
                      {pt}
                    </button>
                  ))}
                </div>
              </div>

              {/* Optional Extra Prompt */}
              <div className="composer-field-row">
                <label htmlFor="creative-prompt" className="composer-label">
                  <span className="composer-label-title">一句话补充需求</span>
                  <span>选填</span>
                </label>
                <textarea
                  id="creative-prompt"
                  aria-describedby="start-hint"
                  className="composer-prompt composer-prompt-sm"
                  placeholder={EXTRA_PLACEHOLDER}
                  value={extraPrompt}
                  onChange={(e) => setExtraPrompt(e.target.value)}
                />
              </div>

              {activeTemplateId && <div className="composer-selection">
                <Film className="size-4" />
                <span>{template?.title ?? (templates.isPending ? "正在加载模板…" : "模板无法加载或已不存在")}</span>
                {templateId && <button onClick={() => useTemplate()}>取消模板</button>}
              </div>}

              <section className="composer-settings" aria-labelledby="composer-settings-title">
                <div className="composer-settings-head">
                  <h2 id="composer-settings-title"><SlidersHorizontal className="size-4" /> 出片设置</h2>
                  {duration !== undefined && <small>{countValue} 镜 · 约 {duration} 秒</small>}
                </div>
                {/* Always keep 2x2 grid slots mounted so toggling 纯音效版 causes zero height shift */}
                <div className="composer-settings-controls">
                  <VideoMenu current={videoValue} choose={setVideo} openSettings={() => setModelsOpen(true)} />
                  {soundOnlyValue ? (
                    <>
                      <div className="control-chip control-chip-locked" aria-disabled="true" title="纯音效版固定 4 镜 · 15 秒">
                        <Clapperboard className="size-4 text-muted" />
                        <span className="min-w-0 grow truncate">4 镜 · 纯音效 15 秒</span>
                      </div>
                      <div className="control-chip control-chip-locked" aria-disabled="true" title="已开启纯音效版，无口播配音">
                        <MicOff className="size-4 text-muted" />
                        <span className="min-w-0 grow truncate">已关闭口播配音</span>
                      </div>
                    </>
                  ) : (
                    <>
                      <ShotCountMenu count={countValue} choose={setCount} durations={durations} />
                      <VoiceMenu voice={voiceValue} choose={setVoice} />
                    </>
                  )}
                </div>
                <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-2 text-sm text-secondary">
                  <label className={director ? "inline-flex items-center gap-2 opacity-50" : "inline-flex cursor-pointer items-center gap-2"} title={director ? "导演模式支持逐镜编辑配音" : undefined}>
                    <input
                      className="accent-coffee"
                      type="checkbox"
                      disabled={director}
                      checked={soundOnlyValue}
                      onChange={(e) => setSoundOnly(e.target.checked)}
                    />
                    纯音效版（无口播）
                  </label>
                </div>
              </section>
              <div className="composer-start">
                <div id="start-hint" role="status" className="min-w-0 flex-1">
                  {showModelSetup ? (
                    <button className="studio-text-action" onClick={() => setModelsOpen(true)}>{startHint}</button>
                  ) : showMissingWarn ? (
                    <span className="composer-hint-warn">
                      <AlertCircle className="size-4 shrink-0" />
                      <span>{startHint}</span>
                    </span>
                  ) : (
                    <small>{startHint}</small>
                  )}
                </div>
                <Button
                  size="lg"
                  icon={director ? <Clapperboard className="size-4" /> : <WandSparkles className="size-4" />}
                  disabled={hardDisabled}
                  loading={start.isPending}
                  onClick={handleSubmit}
                >
                  {director ? "进入导演模式" : "一键出片"}
                </Button>
              </div>
              {!director && (estimate.isError || modelChoices.isError) && <button className="studio-text-action" onClick={() => { void modelChoices.refetch(); if (videoValue) void estimate.refetch(); }}>重试出片设置</button>}
              {failedProject && <Link className="mt-2 block text-sm text-danger underline" to={`/p/${failedProject}`}>打开已创建的草稿继续</Link>}
            </div>
          </div>
        </Card>
        <div className="studio-home-links">
          <button onClick={() => setReplay(true)}><Play className="size-4" /> 看 AI 拍一支</button>
          <button onClick={() => { catalogTitle.current?.scrollIntoView(); catalogTitle.current?.focus({ preventScroll: true }); }}><ArrowDown className="size-4" /> 浏览模板</button>
          <button disabled={start.isPending || !currentEstimate || preparingTemplate} onClick={() => start.mutate(true)}>用冰抹茶拿铁示例出片</button>
        </div>
        <aside className="studio-template" aria-label="模板预览">
          {visibleTemplate && !waitForReuse ? <>
            <div className="studio-template-cover">
              {visibleTemplate.cover_url ? <img src={visibleTemplate.cover_url} alt={`${visibleTemplate.title}封面`} /> : <Film className="size-8 text-muted" aria-label="暂无封面" />}
            </div>
            <div className="studio-template-copy" aria-live="polite">
              <small>{template ? "当前模板" : "推荐模板"}</small>
              <h2>{previewName}{previewStyle.length > 0 && <span className="studio-template-style"><span className="studio-template-separator"> · </span>{previewStyle.join(" · ")}</span>}</h2>
              <p>{visibleTemplate.category} · {visibleTemplate.style_bible.pace}</p>
              <p className="mt-1 tabular-nums">{visibleTemplate.shot_count} 镜 · 约 {visibleTemplate.duration} 秒</p>
              <button className="studio-text-action" onClick={() => setOpenTemplate(visibleTemplate)}>查看模板 <ArrowUpRight className="size-4" /></button>
            </div>
          </> : <div className="studio-template-empty" role="status">
            {(templates.isPending || waitForReuse) && <Spinner />}
            <span>{templates.isPending || waitForReuse ? "正在加载模板…" : preparingTemplate ? "当前模板不可用" : templates.isError ? "模板加载失败" : "暂无可推荐的模板"}</span>
            {templates.isError && <Button size="sm" variant="outline" onClick={() => void templates.refetch()}>重试</Button>}
          </div>}
        </aside>
      </div>
      <section className="app-section studio-catalog" aria-labelledby="studio-catalog-title">
        <div className="section-head">
          <h2 ref={catalogTitle} id="studio-catalog-title" tabIndex={-1}>从模板开始</h2>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1" aria-label="按场景筛选模板">
              {FILTERS.map(([id, label]) => <button key={id} className="goal-chip" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
            </div>
            <Link to="/library" className="studio-text-action">进入素材模板库 <ArrowUpRight className="size-4" /></Link>
          </div>
        </div>
        {templates.isPending && <p className="studio-message" role="status"><Spinner /> 正在加载模板…</p>}
        {templates.isError && <div className="studio-message"><p>模板加载失败</p><Button size="sm" variant="outline" onClick={() => void templates.refetch()}>重试</Button></div>}
        {templates.data && <div className="studio-template-grid">
          {templates.data.filter((item) => !filter || item.goal === filter).map((item) => (
            <button key={item.id} className="template-tile" data-selected={item.id === activeTemplateId} onClick={() => setOpenTemplate(item)}>
              <div className="template-tile-cover">
                {item.cover_url ? <img src={item.cover_url} alt="" className={item.mine ? "template-tile-custom-cover" : undefined} loading="lazy" /> : <Film className="size-7 text-muted" />}
                {item.id === activeTemplateId && <span className="template-selected">当前模板</span>}
              </div>
              <span className="template-tile-copy">
                <b>{item.title}</b><small>{item.mine ? "我的模板" : goalLabel(item.goal)} · {item.duration} 秒</small>
              </span>
            </button>
          ))}
          {!templates.data.some((item) => !filter || item.goal === filter) && <p className="studio-message col-span-full">这个场景还没有模板。</p>}
        </div>}
      </section>
      <button className="mt-10 inline-flex items-center gap-1.5 text-sm text-muted hover:underline" onClick={() => setAbout(true)}><Info className="size-4" /> 模型与音乐署名</button>
      <DemoReplay open={replay} onClose={() => setReplay(false)} />
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
      {openTemplate && <TemplatePreviewDialog template={openTemplate} onDismiss={() => setOpenTemplate(null)} onUse={useTemplate} />}
    </main>
  );
}
