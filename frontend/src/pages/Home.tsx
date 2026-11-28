import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Clapperboard, Clock, Film, ImagePlus, Info, Play, Store, WandSparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { DemoReplay } from "../components/DemoReplay";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { ShotCountMenu, useVideoChoices, VideoMenu, VoiceMenu, type VideoChoice } from "../components/ProductionControls";
import { WorksCard } from "../components/WorksCard";
import { Button, Card, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";
import { GOALS, goalLabel, timeRange } from "../lib/production";

const PLACEHOLDER = "例：刚上新桂花燕麦拿铁，22 元，新品第二杯半价，想吸引大学生来打卡";
const FILTERS = [["", "全部"], ["new_launch", "新品"], ["promotion", "促销"], ["seasonal", "节日"], ["visit", "探店"], ["opening", "开业"]];

export default function Home() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const templateId = params.get("template");
  const reuseId = params.get("reuse");
  const [director, setDirector] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const [photoUrls, setPhotoUrls] = useState<string[]>([]);
  const [coverIndex, setCoverIndex] = useState(0);
  const [goal, setGoal] = useState<string | null>(null);
  const [count, setCount] = useState<number | null>(null);
  const [voice, setVoice] = useState<string | null | undefined>();
  const [video, setVideo] = useState<VideoChoice>();
  const [filter, setFilter] = useState("");
  const [about, setAbout] = useState(false);
  const [modelsOpen, setModelsOpen] = useState(false);
  const [replay, setReplay] = useState(false);
  const [failedProject, setFailedProject] = useState<string>();
  const upload = useRef<HTMLInputElement>(null);
  const replace = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const urls = photos.map((file) => URL.createObjectURL(file));
    setPhotoUrls(urls);
    return () => urls.forEach(URL.revokeObjectURL);
  }, [photos]);
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects, refetchInterval: (q) => q.state.data?.some((p) => p.status === "running") ? 2000 : false });
  const templates = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const shop = useQuery({ queryKey: ["shop"], queryFn: api.shop });
  const reuse = useQuery({ queryKey: ["project", reuseId], queryFn: () => api.getProject(reuseId!), enabled: !!reuseId });
  const modelChoices = useVideoChoices();
  const inherited = reuse.data?.project;
  const template = templates.data?.find((item) => item.id === (templateId ?? inherited?.template_id));
  const goalValue = goal ?? (templateId ? template?.goal : inherited?.campaign_goal) ?? "new_launch";
  const countValue = count ?? (templateId ? template?.shot_count : inherited?.target_shot_count ?? template?.shot_count) ?? 4;
  const recommendedVoice = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const templateVoice = recommendedVoice.data?.voices.find((item) => item.available && item.key === template?.voice_key)?.key;
  const voiceValue = voice === undefined ? (templateId ? templateVoice : inherited?.voice_key ?? templateVoice) ?? null : voice;
  const videoValue = video ?? modelChoices.data?.choices.find((item) => item.profileId === inherited?.video_profile_id && item.resolution === inherited?.video_resolution) ?? modelChoices.data?.active;
  const estimate = useQuery({
    queryKey: ["estimate", countValue, videoValue?.profileId, videoValue?.resolution],
    queryFn: () => api.estimate(countValue, videoValue?.profileId, videoValue?.resolution),
    enabled: !!videoValue,
  });

  const start = useMutation({
    mutationFn: async (demo: boolean) => {
      setFailedProject(undefined);
      const settings = {
        raw_prompt: prompt.trim(),
        campaign_goal: goalValue,
        target_shot_count: countValue,
        template_id: template?.id ?? null,
        voice_key: voiceValue,
        video_profile_id: videoValue?.profileId,
        video_resolution: videoValue?.resolution,
      };
      let id = reuseId;
      try {
        if (demo) {
          ({ id } = await api.createDemo());
          await api.patchProject(id, { ...settings, template_id: template?.id ?? templates.data?.[0]?.id ?? null });
        } else if (id) {
          await api.patchProject(id, settings);
          if (photos.length) {
            const data = await api.getProject(id);
            for (const image of data.images) await api.deleteImage(id, image.id);
            await api.upload(id, photos);
          }
          if (director && settings.raw_prompt) await api.analyze(id, settings.raw_prompt);
        } else {
          ({ id } = await api.createProject(settings));
          if (photos.length) await api.upload(id, photos);
        }
        if (!director || demo) {
          if (reuseId && !demo) await api.analyze(id, settings.raw_prompt);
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
    if (!files?.length) return;
    if (replacing) {
      setPhotos((current) => current.map((file, index) => index === coverIndex ? files[0] : file));
    } else {
      setPhotos((current) => [...current, ...Array.from(files)].slice(0, 3));
    }
  }

  return (
    <main className="app-width pb-18">
      <div className="page-head">
        <h1>给店里拍一条短片</h1>
        <p>传一张商品照片，说一句你想怎么宣传。</p>
      </div>
      <Card className="composer">
        <div className="composer-tabs" aria-label="创作模式">
          <button aria-pressed={!director} onClick={() => setDirector(false)}><WandSparkles className="size-4" /> 快速出片</button>
          <button aria-pressed={director} onClick={() => setDirector(true)}><Clapperboard className="size-[18px]" /> 导演模式</button>
        </div>
        <div className="composer-body">
          <div className="min-w-0">
            <input ref={upload} type="file" accept="image/*" multiple hidden onChange={(e) => { receive(e.currentTarget.files, false); e.currentTarget.value = ""; }} />
            <input ref={replace} type="file" accept="image/*" hidden onChange={(e) => { receive(e.currentTarget.files, true); e.currentTarget.value = ""; }} />
            <div className="composer-photo">
              {photoUrls.length ? (
                <>
                  <img src={photoUrls[coverIndex] ?? photoUrls[0]} alt={`商品照片 ${coverIndex + 1}`} />
                  <div className="absolute top-2 right-2 rounded-full bg-ink/75 px-2 text-xs text-on-coffee">{photoUrls.length} / 3</div>
                  <div className="photo-actions">
                    {photos.length < 3 && <button onClick={() => upload.current?.click()}>加一张</button>}
                    <button onClick={() => replace.current?.click()}>更换</button>
                    <button className="flex-none!" aria-label="移除当前照片" onClick={() => { setPhotos(photos.filter((_, i) => i !== coverIndex)); setCoverIndex(0); }}><X className="size-4" /></button>
                  </div>
                </>
              ) : (
                <button className="grid size-full place-content-center justify-items-center gap-1 text-sm text-secondary hover:bg-sunk" onClick={() => upload.current?.click()}>
                  <ImagePlus className="mb-1 size-7" /> 上传商品照片 <small className="text-muted">最多 3 张，可稍后添加</small>
                </button>
              )}
            </div>
            {photoUrls.length > 1 && <div className="mt-2 flex gap-2">{photoUrls.map((url, i) => <button key={url} aria-label={`查看第 ${i + 1} 张照片`} aria-pressed={i === coverIndex} className="size-8 overflow-hidden rounded-md border border-border-warm aria-pressed:border-coffee" onClick={() => setCoverIndex(i)}><img className="size-full object-cover" src={url} alt="" /></button>)}</div>}
          </div>
          <div className="flex min-w-0 flex-col gap-3.5">
            <textarea aria-label="一句话宣传需求" className="composer-prompt" placeholder={PLACEHOLDER} value={prompt} onChange={(e) => setPrompt(e.target.value)} />
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-1 text-sm text-muted">想拍成</span>
              {GOALS.map(([key, label]) => <button className="goal-chip" aria-pressed={key === goalValue} key={key} onClick={() => setGoal(key)}>{label}</button>)}
            </div>
            {template && <div className="flex flex-wrap items-center gap-1.5 text-sm text-secondary">
              <Film className="size-4" /> {template.title}
              {templateId && <button aria-label="取消模板" onClick={() => { const next = new URLSearchParams(params); next.delete("template"); setParams(next); }}><X className="size-4" /></button>}
            </div>}
            <div className="flex flex-wrap items-center gap-2">
              <VideoMenu current={videoValue} choose={setVideo} openSettings={() => setModelsOpen(true)} />
              <ShotCountMenu count={countValue} choose={setCount} duration={estimate.data?.duration ?? Math.min(30, countValue * 5)} />
              <VoiceMenu voice={voiceValue} choose={setVoice} />
              <div className="ml-auto flex flex-wrap items-center justify-end gap-2.5">
                {estimate.data && <span className="text-sm text-muted"><Clock className="mr-1 inline size-4" />预计 {timeRange(estimate.data.min_seconds, estimate.data.max_seconds)}</span>}
                <Button size="lg" icon={director ? <Clapperboard className="size-4" /> : <WandSparkles className="size-4" />} disabled={!director && (!prompt.trim() || !estimate.data)} loading={start.isPending} onClick={() => start.mutate(false)}>
                  {director ? "进入导演模式" : "一键出片"}
                </Button>
              </div>
            </div>
            {failedProject && <Link className="text-sm text-danger underline" to={`/p/${failedProject}`}>打开已创建的草稿继续</Link>}
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-secondary">
          <Link to="/shop" className="inline-flex items-center gap-1.5 hover:underline"><Store className="size-4" /> {shop.data?.name ? `${shop.data.auto_end_card ? "门店卡" : "店铺资料"} · ${shop.data.name}` : "填写店铺资料"}</Link>
          <button className="inline-flex items-center gap-1.5 hover:underline" onClick={() => setReplay(true)}><Play className="size-4" /> 看 AI 拍一支</button>
          <button className="hover:underline disabled:opacity-50" disabled={start.isPending || !estimate.data} onClick={() => start.mutate(true)}>用桂花燕麦拿铁示例出片</button>
        </div>
      </Card>
      <section className="app-section">
        <div className="section-head">
          <h2>最近作品</h2>
          <Link className="ml-auto inline-flex items-center gap-1.5 text-secondary" to="/works">查看全部 <ArrowRight className="size-4" /></Link>
        </div>
        {projects.data?.length ? <div className="grid gap-4 lg:grid-cols-3">{projects.data.slice(0, 3).map((project) => <WorksCard key={project.id} project={project} />)}</div> :
          <Card className="p-6 text-secondary">{projects.isPending ? "正在加载作品…" : projects.isError ? "最近作品加载失败" : "还没有作品。第一支短片会出现在这里。"}</Card>}
      </section>
      <section className="app-section">
        <div className="section-head flex-wrap">
          <h2>从模板开始</h2>
          <div className="ml-auto flex flex-wrap gap-1">
            {FILTERS.map(([id, label]) => <button key={id} className="goal-chip" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>)}
          </div>
        </div>
        {templates.isError && <p className="text-danger">模板加载失败</p>}
        {templates.isPending && <p className="text-muted">正在加载模板…</p>}
        <div className="grid grid-cols-1 gap-[18px] sm:grid-cols-2 lg:grid-cols-3">
          {templates.data?.filter((item) => !filter || item.goal === filter).map((item) => (
            <Link key={item.id} to={`/templates/${item.id}`} className="template-tile">
              <div className="relative aspect-video overflow-hidden bg-subtle">
                {item.cover_url && <img src={item.cover_url} alt="" className="size-full object-cover" loading="lazy" />}
                <span className="absolute right-2.5 bottom-2.5 rounded-full bg-ink/75 px-2.5 text-xs text-on-coffee">{item.duration} 秒</span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-x-3 px-4 py-3">
                <b className="text-lg">{item.title}</b>
                <span className="text-[13px] text-secondary">{item.mine ? "我的" : goalLabel(item.goal)} · {item.style_bible.pace}</span>
              </div>
            </Link>
          ))}
        </div>
      </section>
      <button className="mt-10 inline-flex items-center gap-1.5 text-sm text-muted hover:underline" onClick={() => setAbout(true)}><Info className="size-4" /> 模型与音乐署名</button>
      <DemoReplay open={replay} onClose={() => setReplay(false)} />
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
    </main>
  );
}
