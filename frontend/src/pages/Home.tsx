import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight, ChevronRight, Clapperboard, Clock, Film, ImagePlus, Info, ListChecks, MicOff, Play, Zap } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { DemoReplay } from "../components/DemoReplay";
import { FactEditor, HomePhotos, type ProductFact, type ProductFacts } from "../components/HomeProductFields";
import { HomeShowcase } from "../components/HomeShowcase";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { ShotCountMenu, useVideoChoices, VideoMenu, VoiceMenu, type VideoChoice } from "../components/ProductionControls";
import { missingQuickFields, normalizePriceNumber, promoFromText, QuickFormComposer } from "../components/QuickFormComposer";
import { EXAMPLE_FACTS, EXAMPLE_PROMPT, SentenceComposer, useSentenceAnalysis } from "../components/SentenceComposer";
import { TemplatePreviewDialog } from "../components/TemplatePreview";
import { Button, Spinner, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";
import { projectUrl, timeRange } from "../lib/production";
import type { FilmTemplate } from "../lib/types";
import "./Home.css";

const FILTERS = [["", "全部"], ["new_launch", "新品"], ["promotion", "促销"], ["seasonal", "时令节日"], ["visit", "探店"], ["opening", "开业"]];
const MODES = [["sentence", "一句话出片", Zap], ["quick", "快速出片", ListChecks], ["director", "导演模式", Clapperboard]] as const;
type HomeMode = (typeof MODES)[number][0];

function amount(priceText = "") {
  return priceText.match(/[0-9]+(?:\.[0-9]{1,2})?/)?.[0] ?? "";
}

export default function Home() {
  const [params] = useSearchParams();
  const reuseId = params.get("reuse");
  return <HomeWorkspace key={reuseId} reuseId={reuseId} />;
}

function HomeWorkspace({ reuseId }: { reuseId: string | null }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const templateId = params.get("template");
  const [mode, setMode] = useState<HomeMode>("sentence");
  const director = mode === "director";
  const quickForm = mode === "quick";
  const [photos, setPhotos] = useState<File[]>([]);
  const [examplePhoto, setExamplePhoto] = useState<File>();
  const [prompt, setPrompt] = useState("");
  const [manualFacts, setManualFacts] = useState<Partial<ProductFacts>>({});
  const [promoChoice, setPromoChoice] = useState<ReturnType<typeof promoFromText>>();
  const [promoDraft, setPromoDraft] = useState("");
  const [attempted, setAttempted] = useState(false);
  const [showManual, setShowManual] = useState(false);
  const [editing, setEditing] = useState<ProductFact>();
  const [sellingPointsInput, setSellingPointsInput] = useState<string>();
  const [extraPrompt, setExtraPrompt] = useState("");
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
  const [error, setError] = useState("");
  const [failedProject, setFailedProject] = useState<string>();
  const draftId = useRef<string | null>(reuseId);
  const photoPicker = useRef<HTMLButtonElement>(null);
  const promptInput = useRef<HTMLTextAreaElement>(null);
  const formRef = useRef<HTMLFormElement>(null);

  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });
  const reuse = useQuery({ queryKey: ["project", reuseId], queryFn: () => api.getProject(reuseId!), enabled: !!reuseId });
  const registry = useQuery({ queryKey: ["models"], queryFn: api.models });
  const modelChoices = useVideoChoices();
  const inherit = reuse.data?.project;
  const inheritedImages = photos.length ? undefined : reuse.data?.images;
  const trimmedPrompt = prompt.trim();
  const { hasPhoto, analyzing, finished, suggestions } = useSentenceAnalysis(!quickForm, photos, inheritedImages, trimmedPrompt);
  const inheritedBrief = !photos.length ? reuse.data?.brief : undefined;
  const exampleFacts = examplePhoto && photos.includes(examplePhoto) && trimmedPrompt === EXAMPLE_PROMPT ? EXAMPLE_FACTS : undefined;
  const recognized = suggestions ?? inheritedBrief;
  const facts: ProductFacts = {
    name: manualFacts.name ?? (recognized?.name || exampleFacts?.name || ""),
    price: manualFacts.price ?? (amount(recognized?.price_text) || exampleFacts?.price || ""),
    promo: manualFacts.promo ?? (recognized?.promo_text || exampleFacts?.promo || ""),
    category: manualFacts.category ?? (recognized?.category || exampleFacts?.category || "饮品"),
  };
  const sellingPoints = sellingPointsInput ?? (recognized?.selling_points ?? []).slice(0, 3).join("、");
  const points = sellingPoints.split(/[、，,\n]/).map((point) => point.trim()).filter(Boolean).slice(0, 3);
  const promo = promoChoice ?? promoFromText(facts.promo);
  const missingFields = quickForm ? missingQuickFields(facts, hasPhoto, promo) : {};
  const missingItems = Object.values(missingFields);

  const activeTemplateId = templateId ?? inherit?.template_id;
  const template = templates.data?.find((item) => item.id === activeTemplateId);
  const goalValue = goal ?? (templateId ? template?.goal : inherit?.campaign_goal) ?? (facts.promo ? "promotion" : "new_launch");
  const soundOnlyValue = !director && (soundOnly ?? inherit?.sound_only ?? false);
  const countValue = soundOnlyValue ? 4 : (count ?? (templateId ? template?.shot_count : inherit?.target_shot_count ?? template?.shot_count) ?? 4);
  const voices = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const mockVoice = registry.data?.slots.tts.some((item) => item.is_mock && item.id === registry.data?.active.tts);
  const templateVoice = !mockVoice && voices.data?.voices.find((item) => item.available && item.key === template?.voice_key)?.key;
  const voiceValue = voice === undefined ? (templateId ? templateVoice : inherit?.voice_key ?? templateVoice) || null : voice;

  const preferredModel = video?.profileId ?? inherit?.video_profile_id;
  const preferredResolution = (video?.resolution ?? inherit?.video_resolution)?.toLowerCase();
  const preferredChoice = modelChoices.data?.choices.find((item) => item.available && item.profileId === preferredModel
    && (preferredResolution ? item.resolution === preferredResolution : item.preferred));
  const mockProfile = registry.data?.slots.video.find((item) => item.id === registry.data?.active.video && item.is_mock);
  const mockChoice = mockProfile?.video_options?.[0];
  const videoValue = preferredChoice ?? (mockProfile && mockChoice
    ? { profileId: mockProfile.id, name: "模拟拍摄", resolution: mockChoice.resolution }
    : modelChoices.data?.active);
  const estimate = useQuery({
    queryKey: ["estimate", countValue, videoValue?.profileId, videoValue?.resolution],
    queryFn: () => api.estimate(countValue, videoValue?.profileId, videoValue?.resolution),
    enabled: !!videoValue,
    placeholderData: keepPreviousData,
  });
  const currentEstimate = videoValue && !estimate.isPlaceholderData ? estimate.data : undefined;
  const preparingTemplate = !!activeTemplateId && !template;
  const waitForReuse = !!reuseId && reuse.isPending;
  const needsVideoModel = modelChoices.isSuccess && !videoValue;
  const hardDisabled = preparingTemplate || waitForReuse || (!!reuseId && reuse.isError) || (!director && !currentEstimate);

  const start = useMutation({
    mutationFn: async () => {
      setError("");
      setFailedProject(undefined);
      const priceText = `${quickForm ? normalizePriceNumber(facts.price) : facts.price} 元`;
      const rawPrompt = [
        `${facts.name.trim()}（${facts.category.trim()}）`, priceText, facts.promo.trim(),
        points.length ? `核心卖点：${points.join("、")}` : "",
        !quickForm && trimmedPrompt && `宣传需求：${trimmedPrompt}`,
        quickForm ? extraPrompt.trim() : extraPrompt.trim() && `补充需求：${extraPrompt.trim()}`,
      ].filter(Boolean).join("，");
      const settings = {
        campaign_goal: goalValue,
        target_shot_count: countValue,
        template_id: template?.id ?? null,
        voice_key: soundOnlyValue ? null : voiceValue,
        sound_only: soundOnlyValue,
        use_native_audio: true,
        video_profile_id: videoValue?.profileId ?? null,
        video_resolution: videoValue?.resolution ?? null,
      };
      const brief = {
        name: facts.name.trim(),
        category: facts.category.trim(),
        price_text: priceText,
        promo_text: facts.promo.trim(),
        shop_name: recognized?.shop_name ?? "",
        selling_points: points,
        ingredients: recognized?.ingredients ?? [],
        // A manual brief can still use its reference photos even when recognition fails.
        visual_features: recognized?.visual_features?.trim() || "商品外观以所传照片为准。",
        lock: !director,
      };
      const existing = draftId.current;
      let id: string;
      if (existing) {
        id = existing;
        await api.patchProject(id, { ...settings, title: brief.name });
      } else {
        ({ id } = await api.createProject({
          ...settings, raw_prompt: rawPrompt, product_name: brief.name, category: brief.category,
          price_text: brief.price_text, promo_text: brief.promo_text, selling_points: brief.selling_points,
        }));
        draftId.current = id;
      }
      if (photos.length) {
        if (existing) {
          const data = await api.getProject(id);
          for (const image of data.images) await api.deleteImage(id, image.id);
        }
        await api.upload(id, photos);
      }
      if (existing) await api.putQuickBrief(id, { ...brief, raw_prompt: rawPrompt });
      else await api.putBrief(id, brief);
      if (!director) await api.autopilot(id);
      return { id, quick: !director };
    },
    onSuccess: ({ id, quick }) => {
      void client.invalidateQueries({ queryKey: ["projects"] });
      void client.invalidateQueries({ queryKey: ["project", id] });
      navigate(quick ? `/film/${id}` : `/p/${id}?step=1`);
    },
    onError: (cause) => {
      setError(errMsg(cause));
      if (draftId.current) {
        setFailedProject(draftId.current);
        void client.invalidateQueries({ queryKey: ["projects"] });
      }
    },
  });

  const example = useMutation({
    mutationFn: async () => {
      const response = await fetch("/home/example-photo.jpg");
      if (!response.ok) throw new Error("示例照片暂时无法打开，请重试。");
      return new File([await response.blob()], "黑糖珍珠鲜奶.jpg", { type: "image/jpeg" });
    },
    onSuccess: (file) => {
      setManualFacts({});
      setPromoChoice(undefined);
      setPromoDraft("");
      setAttempted(false);
      setSellingPointsInput(undefined);
      setError("");
      setPrompt(EXAMPLE_PROMPT);
      setExamplePhoto(file);
      setPhotos([file]);
    },
    onError: (cause) => toast(errMsg(cause)),
  });

  function updateFact(field: ProductFact, value: string) {
    setManualFacts((previous) => ({ ...previous, [field]: value }));
    if (field === "promo" && "placeholder" in promo) setPromoDraft(value);
  }

  function choosePromo(option: typeof promo) {
    const customText = "placeholder" in promo ? facts.promo : promoDraft;
    setPromoDraft(customText);
    setPromoChoice(option);
    setManualFacts((previous) => ({ ...previous, promo: "value" in option ? option.value : customText }));
    if (option.key !== "none" && goal === null) setGoal("promotion");
  }

  function focusQuickField(field: string) {
    const input = formRef.current?.elements.namedItem(field);
    if (input instanceof HTMLInputElement) input.focus();
  }

  function submit() {
    if (hardDisabled || start.isPending || example.isPending) return;
    if (quickForm) {
      if (missingItems.length) {
        const [first] = Object.keys(missingFields);
        setAttempted(true);
        toast(`请先完成必填项：${missingItems.join("、")}`);
        if (first === "photo") photoPicker.current?.focus();
        else focusQuickField(first);
        return;
      }
      start.mutate();
      return;
    }
    if (!hasPhoto) {
      setError("请先添加商品照片。");
      photoPicker.current?.focus();
      return;
    }
    const missing = !facts.name.trim() ? "name" : !facts.price ? "price" : !facts.category.trim() ? "category" : undefined;
    if (missing) {
      setShowManual(true);
      setEditing(missing);
      return;
    }
    start.mutate();
  }

  function applyTemplate(next?: FilmTemplate) {
    const search = new URLSearchParams(params);
    if (next) search.set("template", next.id);
    else if (inherit?.template_id) search.set("template", "");
    else search.delete("template");
    if (next?.id !== template?.id) {
      setGoal(null);
      setCount(null);
      setVoice(undefined);
    }
    setOpenTemplate(null);
    setParams(search, { replace: true });
    if (next) requestAnimationFrame(() => quickForm ? focusQuickField("name") : promptInput.current?.focus());
  }

  const showMissing = attempted && missingItems.length > 0;
  const startHint = start.isPending ? "正在保存商品信息与照片…"
    : waitForReuse || (preparingTemplate && templates.isPending) ? "正在载入创作设置…"
    : reuseId && reuse.isError ? "无法载入这份草稿"
    : preparingTemplate ? "请重新选择模板"
    : showMissing ? `还需：${missingItems.join(" · ")}`
    : director ? "逐步确认与精修"
    : needsVideoModel ? "请先选择视频模型"
    : currentEstimate ? `预计 ${timeRange(currentEstimate.min_seconds, currentEstimate.max_seconds)}`
    : estimate.isError || modelChoices.isError ? "出片设置加载失败"
    : "正在估算出片时间…";
  const visibleTemplates = templates.data?.filter((item) => !filter || item.goal === filter);
  const recent = projects.data?.slice(0, 3);
  const photoField = <HomePhotos files={photos} inheritedUrls={inheritedImages?.map((image) => image.url) ?? []} detailed={quickForm} change={(files) => {
    setPhotos(files);
    setError("");
  }} picker={photoPicker} />;

  return (
    <main className="app-width home-page">
      <div className="studio-page-title home-topline">创作台</div>
      <HomeShowcase />
      <section className="home-composer" aria-label="新建短片">
        <div className="studio-tabs home-modes" role="group" aria-label="出片方式" data-mode={mode}>
          <span className="studio-tab-highlight" aria-hidden="true" />
          {MODES.map(([key, label, Icon]) => <button key={key} type="button" aria-pressed={mode === key} disabled={start.isPending} onClick={() => setMode(key)}><Icon aria-hidden="true" />{label}</button>)}
        </div>
        <div className={`home-compose-body${quickForm ? " home-compose-quick" : ""}`}>
          {quickForm ? <QuickFormComposer formRef={formRef} photos={photoField} photoCount={photos.length || inheritedImages?.length || 0}
            facts={facts} updateFact={updateFact} promo={promo} choosePromo={choosePromo} goal={goalValue} setGoal={setGoal}
            points={points} setPoints={(selected) => setSellingPointsInput(selected.join("、"))}
            note={extraPrompt} setNote={setExtraPrompt} invalid={showMissing ? missingFields : {}} submit={submit} />
            : <SentenceComposer photos={photoField} prompt={prompt} setPrompt={setPrompt} promptRef={promptInput}
              facts={facts} showFacts={showManual || finished || !!recognized?.name || !!exampleFacts || Object.keys(manualFacts).length > 0}
              showManual={() => setShowManual(true)} editFact={setEditing} recognized={!!suggestions} analyzing={analyzing} finished={finished} hasPhoto={hasPhoto}
              goal={goalValue} setGoal={setGoal} points={sellingPoints} setPoints={setSellingPointsInput} note={extraPrompt} setNote={setExtraPrompt} />}
          <section className="home-output" aria-labelledby="home-output-title">
            <h2 id="home-output-title">出片设置</h2>
            <div className="home-settings" role="group" aria-label="出片设置">
              <VideoMenu current={videoValue} choose={setVideo} openSettings={() => setModelsOpen(true)} />
              {soundOnlyValue ? <>
                <span className="control-chip control-chip-locked"><Clapperboard />4 镜 · 纯音效 15 秒</span>
                <span className="control-chip control-chip-locked"><MicOff />已关闭口播配音</span>
              </> : <>
                <ShotCountMenu count={countValue} choose={setCount} durations={estimate.data?.duration_options} />
                <VoiceMenu voice={voiceValue} choose={setVoice} />
              </>}
              {!director && <label className="home-sound-only"><input type="checkbox" className="accent-coffee" checked={soundOnlyValue} onChange={(event) => setSoundOnly(event.target.checked)} />纯音效版（无口播）</label>}
            </div>
            <div className="home-submit">
              <span className="home-eta" role="status" data-invalid={showMissing}><Clock />
                {needsVideoModel && !director ? <button type="button" className="home-inline-action" onClick={() => setModelsOpen(true)}>{startHint}</button> : startHint}
              </span>
              <Button type={quickForm ? "submit" : "button"} form={quickForm ? "home-quick-form" : undefined} className="home-start-button" loading={start.isPending} disabled={hardDisabled || example.isPending} onClick={quickForm ? undefined : submit} icon={<Clapperboard className="size-4" />}>
                {director ? "进入导演模式" : "一键出片"}<ArrowRight className="size-4" />
              </Button>
            </div>
            {!director && (estimate.isError || modelChoices.isError) && <button type="button" className="home-inline-action self-start" onClick={() => {
              void modelChoices.refetch();
              if (videoValue) void estimate.refetch();
            }}>重试出片设置</button>}
          </section>
          {(error || failedProject) && <p className="home-form-error" role="alert">{error} {failedProject && <Link className="underline" to={`/p/${failedProject}`}>打开草稿</Link>}</p>}
        </div>
      </section>

      <div className="home-actions" aria-label="体验示例">
        <button type="button" onClick={() => setReplay(true)}><Play className="size-4" />看 AI 拍一支</button>
        <button type="button" disabled={start.isPending || example.isPending} onClick={() => example.mutate()}>{example.isPending ? <Spinner /> : <ImagePlus className="size-4" />}用示例商品体验</button>
        {activeTemplateId && <span className="home-chosen-template">
          {template?.title ?? (templates.isPending ? "正在加载模板…" : "模板无法加载或已不存在")}
          <button type="button" onClick={() => applyTemplate()}>取消模板</button>
        </span>}
      </div>

      <section className="home-collection" id="templates" aria-labelledby="home-template-title">
        <div className="home-section-head">
          <h2 id="home-template-title">从模板开始</h2>
          <Link to="/library" className="home-inline-action" aria-label="查看全部风格模板">
            全部模板 <ChevronRight className="size-4" />
          </Link>
        </div>
        <div className="studio-filters mb-2" role="group" aria-label="筛选模板">
          {FILTERS.map(([key, label]) => <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}
        </div>
        {templates.isPending && <p className="studio-message" role="status"><Spinner />正在加载模板…</p>}
        {templates.isError && <div className="studio-message"><p>模板加载失败</p><Button size="sm" variant="outline" onClick={() => void templates.refetch()}>重试</Button></div>}
        {visibleTemplates?.length ? <div className="home-template-wall">
          {visibleTemplates.map((item) => {
            const [name, ...style] = item.title.split(" · ");
            const description = item.mine ? "我的模板" : [style.join(" · "), item.category].filter(Boolean).join(" · ");
            return <button key={item.id} type="button" className="home-template" onClick={() => setOpenTemplate(item)}>
              <span className="home-template-cover">
                {item.cover_url ? <img src={item.cover_url} alt="" loading="lazy" /> : <Film className="size-7 text-muted" />}
                {item.id === activeTemplateId && <span className="home-template-current">当前模板</span>}
              </span>
              <span className="home-template-copy"><span><strong>{name}</strong><small>{description}</small></span><ArrowUpRight /></span>
            </button>;
          })}
        </div> : templates.data && <p className="studio-message">这个场景还没有模板。</p>}
      </section>

      <section className="home-collection home-works" aria-labelledby="home-works-title">
        <div className="home-section-head">
          <h2 id="home-works-title">最近作品</h2>
          <Link to="/works" className="home-inline-action">全部作品 <ChevronRight className="size-4" /></Link>
        </div>
        {recent?.length ? <div className="home-work-list">
          {recent.map((item) => <Link key={item.id} to={projectUrl(item)} className="home-work">
            <span className="home-work-cover">{item.thumb ? <img src={item.thumb} alt="" loading="lazy" /> : <Film className="size-5 text-muted" />}</span>
            <span className="min-w-0">
              <strong className="block truncate">{item.title}</strong>
              <small>{item.status === "done" ? `${Math.round(item.duration)} 秒 · 已完成` : item.status === "running" ? "拍摄中" : "草稿"}</small>
            </span>
            <ChevronRight className="ml-auto size-4 text-muted" />
          </Link>)}
        </div> : <p className="studio-message" role="status">{projects.isPending ? "正在加载作品…" : projects.isError ? "作品加载失败" : "拍好的短片会出现在这里。"}</p>}
      </section>

      <button type="button" className="home-credits" onClick={() => setAbout(true)}><Info className="size-4" />模型与音乐署名</button>
      <DemoReplay open={replay} onClose={() => setReplay(false)} />
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
      {openTemplate && <TemplatePreviewDialog template={openTemplate} onDismiss={() => setOpenTemplate(null)} onUse={applyTemplate} />}
      {editing && <FactEditor key={editing} field={editing} initialValue={facts[editing]} close={() => setEditing(undefined)} save={(value) => {
        updateFact(editing, value);
        if (editing === "promo") {
          setPromoChoice(undefined);
          if ("placeholder" in promoFromText(value)) setPromoDraft(value);
        }
      }} />}
    </main>
  );
}
