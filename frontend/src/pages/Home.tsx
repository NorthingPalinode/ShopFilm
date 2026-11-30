import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight, Check, ChevronDown, ChevronRight, Clapperboard, Clock, Film, ImagePlus, Info, MicOff, Play, SlidersHorizontal, Sparkles, Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { DemoReplay } from "../components/DemoReplay";
import { FactChips, FactEditor, HomePhotos, type ProductFact, type ProductFacts } from "../components/HomeProductFields";
import { HomeShowcase } from "../components/HomeShowcase";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { ShotCountMenu, useVideoChoices, VideoMenu, VoiceMenu, type VideoChoice } from "../components/ProductionControls";
import { TemplatePreviewDialog } from "../components/TemplatePreview";
import { Button, Spinner, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";
import { GOALS, projectUrl, timeRange } from "../lib/production";
import type { FilmTemplate, ProjectState } from "../lib/types";
import "./Home.css";

const EXAMPLE = "刚上新黑糖珍珠鲜奶，18 元，第二杯半价。";
const FILTERS = [["", "全部"], ["new_launch", "新品"], ["promotion", "促销"], ["seasonal", "节日"], ["visit", "探店"], ["opening", "开业"]];
type Analysis = Awaited<ReturnType<typeof api.analyzeQuick>>;
type AnalysisResult = {
  files: File[];
  inheritedImages?: ProjectState["images"];
  prompt: string;
  details: Analysis | null;
};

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
  const [director, setDirector] = useState(false);
  const [photos, setPhotos] = useState<File[]>([]);
  const [prompt, setPrompt] = useState("");
  const [analysis, setAnalysis] = useState<AnalysisResult>();
  const [manualFacts, setManualFacts] = useState<Partial<ProductFacts>>({});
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

  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });
  const reuse = useQuery({ queryKey: ["project", reuseId], queryFn: () => api.getProject(reuseId!), enabled: !!reuseId });
  const registry = useQuery({ queryKey: ["models"], queryFn: api.models });
  const modelChoices = useVideoChoices();
  const inherit = reuse.data?.project;
  const inheritedImages = photos.length ? undefined : reuse.data?.images;
  const hasPhoto = !!(photos.length || inheritedImages?.length);
  const trimmedPrompt = prompt.trim();
  const canAnalyze = hasPhoto && !!trimmedPrompt;
  const currentAnalysis = analysis?.files === photos && analysis.prompt === trimmedPrompt && analysis.inheritedImages === inheritedImages ? analysis : undefined;
  const analyzing = canAnalyze && !currentAnalysis;
  const suggestions = currentAnalysis?.details;
  const inheritedBrief = !photos.length ? reuse.data?.brief : undefined;
  const facts: ProductFacts = {
    name: manualFacts.name ?? suggestions?.name ?? inheritedBrief?.name ?? "",
    price: manualFacts.price ?? amount(suggestions?.price_text ?? inheritedBrief?.price_text),
    promo: manualFacts.promo ?? suggestions?.promo_text ?? inheritedBrief?.promo_text ?? "",
    category: manualFacts.category ?? (suggestions?.category || inheritedBrief?.category || "饮品"),
  };
  const sellingPoints = sellingPointsInput ?? (suggestions?.selling_points ?? inheritedBrief?.selling_points ?? []).slice(0, 3).join("、");

  useEffect(() => {
    if (!canAnalyze) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(45000)]);
      try {
        const files = photos.length ? photos : await Promise.all((inheritedImages ?? []).map(async (image) => {
          const response = await fetch(image.url, { signal });
          if (!response.ok) throw new Error("照片无法读取");
          const blob = await response.blob();
          return new File([blob], "product.jpg", { type: blob.type });
        }));
        const details = await api.analyzeQuick(files, trimmedPrompt, signal);
        if (!controller.signal.aborted) setAnalysis({ files: photos, inheritedImages, prompt: trimmedPrompt, details });
      } catch {
        if (!controller.signal.aborted) setAnalysis({ files: photos, inheritedImages, prompt: trimmedPrompt, details: null });
      }
    }, 850);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [photos, inheritedImages, trimmedPrompt, canAnalyze]);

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
      const points = sellingPoints.split(/[、，,\n]/).map((point) => point.trim()).filter(Boolean).slice(0, 3);
      const priceText = `${facts.price} 元`;
      const rawPrompt = [
        `${facts.name}（${facts.category}）`, priceText, facts.promo,
        points.length ? `核心卖点：${points.join("、")}` : "",
        trimmedPrompt && `宣传需求：${trimmedPrompt}`,
        extraPrompt.trim() && `补充需求：${extraPrompt.trim()}`,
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
      const recognized = suggestions ?? inheritedBrief;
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
      setSellingPointsInput(undefined);
      setError("");
      setPrompt(EXAMPLE);
      setPhotos([file]);
    },
    onError: (cause) => toast(errMsg(cause)),
  });

  function submit() {
    if (hardDisabled || start.isPending) return;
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
    if (next) requestAnimationFrame(() => promptInput.current?.focus());
  }

  const readyHint = suggestions ? "识别建议 · 点击可改"
    : canAnalyze && currentAnalysis ? "暂时没能识别，请点击胶囊填写"
    : analyzing ? "正在整理商品信息…"
    : hasPhoto ? "写一句宣传需求，或手动填写商品信息"
    : "照片和一句话填好后，AI 会整理商品信息";
  const startHint = start.isPending ? "正在保存商品信息与照片…"
    : waitForReuse || (preparingTemplate && templates.isPending) ? "正在载入创作设置…"
    : reuseId && reuse.isError ? "无法载入这份草稿"
    : preparingTemplate ? "请重新选择模板"
    : director ? "逐步确认与精修"
    : needsVideoModel ? "请先选择视频模型"
    : currentEstimate ? `预计 ${timeRange(currentEstimate.min_seconds, currentEstimate.max_seconds)}`
    : estimate.isError || modelChoices.isError ? "出片设置加载失败"
    : "正在估算出片时间…";
  const visibleTemplates = templates.data?.filter((item) => !filter || item.goal === filter);
  const recent = projects.data?.slice(0, 3);

  return (
    <main className="home-page">
      <div className="home-topline">创作台</div>
      <HomeShowcase />
      <section className="home-composer" aria-label="新建短片">
        <div className="home-modes" role="group" aria-label="出片方式">
          <button type="button" aria-pressed={!director} onClick={() => setDirector(false)}><Zap />快速出片</button>
          <button type="button" aria-pressed={director} onClick={() => setDirector(true)}><Clapperboard />导演模式</button>
        </div>
        <div className="home-compose-body">
          <div className="home-entry">
            <HomePhotos files={photos} inheritedUrls={inheritedImages?.map((image) => image.url) ?? []} change={(files) => {
              setPhotos(files);
              setError("");
            }} picker={photoPicker} />
            <div className="home-brief">
              <label htmlFor="home-prompt">你想怎么宣传？</label>
              <textarea ref={promptInput} id="home-prompt" rows={2} maxLength={240} value={prompt} placeholder={`例：${EXAMPLE}`} onChange={(event) => setPrompt(event.target.value)} />
            </div>
          </div>
          <div className="home-facts">
            <div className="home-fact-status" data-ready={!!suggestions}>
              <span role="status">
                {analyzing ? <Spinner /> : suggestions ? <Check /> : <Sparkles />}
                {readyHint}
              </span>
              {!showManual && !currentAnalysis && !inheritedBrief?.name && <button type="button" className="home-inline-action" onClick={() => setShowManual(true)}>手动填写</button>}
            </div>
            {(showManual || !!currentAnalysis || !!inheritedBrief?.name) && <FactChips facts={facts} edit={setEditing} />}
          </div>
          <details className="home-more">
            <summary><SlidersHorizontal />更多设置<ChevronDown /></summary>
            <div className="home-extra">
              <label>宣传目标<select value={goalValue} onChange={(event) => setGoal(event.target.value)}>{GOALS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
              <label>卖点 <small>选填</small><input maxLength={80} value={sellingPoints} onChange={(event) => setSellingPointsInput(event.target.value)} placeholder="例：鲜奶打底、现煮珍珠" /></label>
              <label className="home-extra-note">补充需求 <small>选填</small><textarea rows={2} maxLength={180} value={extraPrompt} onChange={(event) => setExtraPrompt(event.target.value)} placeholder="例：画面用午后阳光的感觉" /></label>
            </div>
          </details>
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
              <span className="home-eta" role="status"><Clock />
                {needsVideoModel && !director ? <button type="button" className="home-inline-action" onClick={() => setModelsOpen(true)}>{startHint}</button> : startHint}
              </span>
              <Button type="button" className="home-start-button" loading={start.isPending} disabled={hardDisabled || example.isPending} onClick={submit} icon={<Clapperboard className="size-4" />}>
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
          <div className="home-filters" role="group" aria-label="筛选模板">
            {FILTERS.map(([key, label]) => <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}
          </div>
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
        setManualFacts((previous) => ({ ...previous, [editing]: value }));
      }} />}
    </main>
  );
}
