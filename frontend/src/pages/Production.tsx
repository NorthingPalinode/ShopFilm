import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpenText, Check, CheckCircle2, ChevronRight, Clapperboard, Clock, Copy, QrCode, Save, WandSparkles } from "lucide-react";
import QRCode from "qrcode";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { FilmDownload, useFilmChecklist } from "../components/FilmDownload";
import { FilmPlayer, type FilmShot } from "../components/FilmPlayer";
import { PublishCovers } from "../components/PublishCovers";
import { Badge, Button, Card, PageHeading, errMsg, Spinner, toast } from "../components/ui";
import { api } from "../lib/api";
import { useFinishedPreview, useProject, useProjectAction } from "../lib/hooks";
import { aspectCss, aspectLabel, filmDuration, timeRange } from "../lib/production";
import type { FinishedPreview, Job, ProjectState } from "../lib/types";

const PIPELINE = ["看懂照片", "构思方案", "写口播、试配与首帧", "按配音拍视频", "合成成片"];

function Shooting({ data }: { data: ProjectState }) {
  const { project, shots } = data;
  const pipeline = project.sound_only ? ["看懂照片", "构思方案", "设计卖点贴片与首帧", "拍摄视频", "合成成片"] : PIPELINE;
  const { step, progress, remaining_seconds, model } = project.production;
  const restart = useProjectAction(project.id, () => api.autopilot(project.id));
  const error = project.autopilot?.error || (data.preview?.status === "failed" ? data.preview.error : "");
  const keyframes = shots.filter((shot) => shot.keyframe_url).length;
  const videos = shots.filter((shot) => shot.active_video_task_id && !shot.video_too_short).length;
  return (
    <>
      <PageHeading title={project.title} icon={Clapperboard}
        status={<Badge tone={error ? "bad" : "warn"}>{error ? "需要处理" : "拍摄中"}</Badge>}
        detail={`${import.meta.env.DEV || !data.providers.video.is_mock ? model : "视频拍摄"} · ${aspectLabel(project.aspect_ratio)}`} />
      {error && <Card className="mb-4 p-4"><p className="text-danger">{error}</p><div className="mt-2 flex flex-wrap gap-2">
        <Button size="sm" loading={restart.isPending} onClick={() => restart.mutate(undefined)}>重试一键出片</Button>
        <Link className="ml-2 self-center text-sm underline" to={`/p/${project.id}?step=${step}`}>打开导演模式</Link>
      </div></Card>}
      <Card className="p-4 sm:p-6">
        <div className="flex flex-wrap items-baseline gap-2">
          <b className="text-xl sm:text-2xl">{error ? `停在第 ${step} 步` : `约 ${timeRange(remaining_seconds, remaining_seconds)}`}</b>
          {!error && <span className="text-secondary">后完成，可以先去忙</span>}
          <span className="ml-auto font-mono text-sm text-muted">{progress}%</span>
        </div>
        <progress className="work-progress mt-3 h-2 w-full" aria-label="拍摄进度" value={progress} max={100} />
        <div className="my-5 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
          {Array.from({ length: shots.length || project.target_shot_count }, (_, i) => {
            const shot = shots[i];
            const recording = shot && (shot.keyframe_task?.status === "running" || shot.video_versions.some((version) => version.status === "running"));
            return (
              <div key={shot?.id ?? i} className="overflow-hidden rounded-xl border border-border-warm">
                <div className="relative grid place-items-center overflow-hidden bg-subtle" style={{ aspectRatio: aspectCss(project.aspect_ratio) }}>
                  {shot?.keyframe_url && <img className={`size-full object-cover ${recording ? "blur-sm" : ""}`} src={shot.keyframe_url} alt="" />}
                  {!shot?.keyframe_url && <Clapperboard className="size-6 text-muted" />}
                  {recording && <span className="absolute inset-0 grid place-items-center bg-ink/20 text-on-coffee"><Spinner className="size-6" /></span>}
                </div>
                <div className="px-2 py-2 text-[13px]"><b className="block truncate">{String(i + 1).padStart(2, "0")} {shot?.title ?? "镜头准备中"}</b>
                  <span className={shot?.active_video_task_id && !shot.video_too_short ? "text-success" : "text-muted"}>{recording ? "拍摄中" : shot?.video_too_short ? "待重拍" : shot?.active_video_task_id ? "完成" : "等待中"}</span>
                </div>
              </div>
            );
          })}
        </div>
        <div className="flex flex-wrap gap-2" aria-label="拍摄步骤">
          {pipeline.map((label, i) => <span key={label} className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm ${step > i + 1 ? "bg-success-soft text-success" : step === i + 1 ? "bg-coffee text-on-coffee" : "bg-subtle text-muted"}`}>
            {step > i + 1 && <Check className="size-4" />}{label} {i === 2 && shots.length ? `${keyframes}/${shots.length}` : i === 3 && shots.length ? `${videos}/${shots.length}` : ""}
          </span>)}
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <p className="inline-flex gap-2 text-sm text-muted"><Clock className="mt-0.5 size-4" />离开页面后会继续拍摄。</p>
          <Link to="/works" className="studio-text-action">返回我的作品 <ArrowRight className="size-4" /></Link>
        </div>
      </Card>
      <Card className="mt-5 p-4 sm:p-6">
        <h2 className="studio-panel-title mb-3 flex items-center gap-2 text-xl font-extrabold"><BookOpenText className="size-5 text-coffee" />导演手记</h2>
        {project.journal.length ? <ol className="space-y-3">{project.journal.map((entry, i) => <li key={i} className="border-l-2 border-strong pl-3">
          <p className="text-xs text-muted">{entry.t && new Date(entry.t).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })} · {PIPELINE[entry.step - 1]}</p>
          <p>{entry.text}</p>
        </li>)}</ol> : <p className="text-muted">{project.autopilot?.message ?? "导演正在准备这条短片。"}</p>}
      </Card>
    </>
  );
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制", "info");
  } catch {
    toast("无法访问剪贴板，请选中文案手动复制");
  }
}

function PhoneShare({ data, hasPack }: { data: ProjectState; hasPack: boolean }) {
  const { project, preview } = data;
  const ready = hasPack && !project.publish_stale && !data.preview_stale && preview?.status === "succeeded";
  const share = useQuery({
    queryKey: ["film-qr", project.id, preview?.signature, ready],
    enabled: ready,
    staleTime: 60_000,
    retry: false,
    queryFn: async () => {
      const { url } = await api.shareFilm(project.id);
      return { url, image: await QRCode.toDataURL(url, { width: 180, margin: 3, errorCorrectionLevel: "M" }) };
    },
  });
  return (
    <div className="min-w-0 rounded-xl border border-border-warm p-3">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold"><QrCode className="size-4 text-coffee" /> 手机扫码打开</h3>
      {ready && share.data ? (
        <>
          <a href={share.data.url} target="_blank" rel="noreferrer" className="mt-2 inline-block rounded border border-border-warm bg-white" aria-label="打开手机分享页">
            <img src={share.data.image} className="size-25 rounded" alt="手机分享二维码" />
          </a>
          <p className="mt-1 text-xs text-secondary">手机和电脑连同一个 Wi-Fi，即可扫码打开。</p>
        </>
      ) : ready && share.isFetching ? (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-secondary" role="status"><Spinner className="size-3.5" /> 正在准备二维码…</p>
      ) : ready && share.isError ? (
        <div className="mt-2 text-xs text-secondary" role="status">
          <p>{share.error instanceof TypeError ? "暂时无法打开分享，请检查电脑网络。" : errMsg(share.error)}</p>
          <Button size="sm" variant="ghost" className="mt-1 px-0" onClick={() => void share.refetch()}>重试扫码</Button>
        </div>
      ) : (
        <p className="mt-2 text-xs text-secondary">{!hasPack || project.publish_stale ? "发布文案准备好后，这里会显示二维码。" : "成片预览更新后，这里会显示二维码。"}</p>
      )}
    </div>
  );
}

function PublishAssistant({ data }: { data: ProjectState }) {
  const { project } = data;
  const [platform, setPlatform] = useState<"douyin" | "xiaohongshu">("douyin");
  const [titleIndex, setTitleIndex] = useState(0);
  const [checked, setChecked] = useState(false);
  const generate = useProjectAction(project.id, () => api.publishPack(project.id));
  const checklist = useFilmChecklist(data);
  const dual = project.publish_pack && "douyin" in project.publish_pack ? project.publish_pack : null;
  const pack = dual?.[platform];
  const title = pack?.titles[titleIndex] ?? pack?.titles[0] ?? "";
  const tags = pack?.hashtags.map((tag) => "#" + tag).join(" ") ?? "";
  const fullCopy = [title, pack?.body, tags].filter(Boolean).join("\n\n");
  const blocking = checklist.data?.items.filter((item) => item.blocking && !item.ok) ?? [];
  return (
    <Card className="self-start p-4 sm:p-6">
      <h2 id="publish-heading" tabIndex={-1} className="section-title mb-3">发布助手</h2>
      <div className="studio-filters mb-4" role="group" aria-label="发布平台">
        {(["douyin", "xiaohongshu"] as const).map((key) => <button key={key} aria-pressed={key === platform} onClick={() => { setPlatform(key); setTitleIndex(0); }}>{key === "douyin" ? "抖音" : "小红书"}</button>)}
      </div>
      {pack ? (
        <>
          {project.publish_stale && <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-accent-soft p-3 text-sm"><span>作品已修改，请更新发布文案。</span><Button size="sm" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>更新文案</Button></div>}
          {!project.publish_stale && project.publish_cover_outdated && <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            {dual?.cover_art_fallback && <p className="text-muted">当前使用成片首帧作为封面底图。</p>}
            <Button size="sm" variant="outline" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>
              {dual?.cover_art_fallback ? "重试生成封面" : "更新封面"}
            </Button>
          </div>}
          <section>
            <h3 className="mb-1 text-sm font-semibold">标题</h3>
            <div className="flex min-w-0 items-center gap-2 rounded-xl border border-border-warm bg-canvas p-2.5">
              <p className="min-w-0 flex-1 break-words font-medium">{title}</p>
              <Button size="sm" variant="outline" disabled={project.publish_stale || !title} icon={<Copy className="size-3.5" />} onClick={() => void copyText(title)}>复制</Button>
            </div>
            {pack.titles.length > 1 && <button className="mt-1.5 flex items-center gap-1 text-left text-sm text-secondary hover:underline" onClick={() => setTitleIndex((titleIndex + 1) % pack.titles.length)}>
              换一个 <ChevronRight className="size-4" /> <span className="line-clamp-1">{pack.titles[(titleIndex + 1) % pack.titles.length]}</span>
            </button>}
          </section>
          <section className="mt-4">
            <div className="mb-1 flex items-center justify-between"><h3 className="text-sm font-semibold">发布文案</h3><Button size="sm" variant="ghost" disabled={project.publish_stale} icon={<Copy className="size-3.5" />} onClick={() => void copyText([pack.body, tags].join("\n\n"))}>复制</Button></div>
            <div className="rounded-xl border border-border-warm bg-canvas p-3"><p className="whitespace-pre-wrap break-words">{pack.body}</p><p className="mt-2 break-words text-sm text-secondary">{tags}</p></div>
          </section>
          <div className="my-4 grid gap-3 lg:grid-cols-2">
            {(pack.cover_url || pack.landscape_cover_url) && <div className="rounded-xl border border-border-warm p-3"><PublishCovers pack={pack} platform={platform} /></div>}
            <PhoneShare data={data} hasPack />
          </div>
        </>
      ) : <div className="mb-4 space-y-3"><Button size="sm" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>生成双平台发布文案</Button><PhoneShare data={data} hasPack={false} /></div>}
      <label className="flex items-start gap-2 rounded-xl bg-subtle p-3 text-sm">
        <input type="checkbox" className="mt-1 accent-coffee" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        <span>商品价格与活动已核对，商品外观与实物一致</span>
      </label>
      {checklist.data?.items.some((item) => item.key === "ad_law" && item.ok) && <p className="mt-2 flex items-center gap-1 text-sm text-success"><CheckCircle2 className="size-4" />已通过极限词检查</p>}
      {blocking.length > 0 && <ul className="mt-2 space-y-1 text-sm text-danger">{blocking.map((item) => <li key={item.key}>{item.detail || item.label}</li>)}</ul>}
      {checklist.isError && <Button size="sm" variant="ghost" onClick={() => void checklist.refetch()}>重新检查</Button>}
      <div className="mt-4 flex flex-wrap items-start gap-2">
        <FilmDownload data={data} checked={checked} checklist={checklist} />
        <Button variant="outline" disabled={!pack || project.publish_stale} icon={<Copy className="size-4" />} onClick={() => void copyText(fullCopy)}>复制文案</Button>
      </div>
    </Card>
  );
}

function FinishedFilm({ data, preview, saved }: { data: ProjectState; preview: Job; saved?: FinishedPreview }) {
  const ratio = preview.aspect_ratio ?? data.project.aspect_ratio;
  const { project, shots } = data;
  const navigate = useNavigate();
  const client = useQueryClient();
  const reuse = useMutation({ mutationFn: () => api.reuseProject(project.id), onSuccess: ({ id }) => navigate(`/create?reuse=${id}`), onError: (error) => toast(errMsg(error)) });
  const save = useMutation({ mutationFn: () => api.saveTemplate(project.id), onSuccess: () => { void client.invalidateQueries({ queryKey: ["templates"] }); toast("已存为我的模板", "info"); }, onError: (error) => toast(errMsg(error)) });
  const refresh = useProjectAction(project.id, () => api.preview(project.id));
  const updating = refresh.isPending || data.preview?.status === "pending" || data.preview?.status === "rendering";
  const failed = data.preview?.status === "failed";
  const pack = project.publish_pack && "douyin" in project.publish_pack && !project.publish_stale ? project.publish_pack.douyin : null;
  const cover = ratio === "16:9" ? pack?.landscape_cover_url : pack?.cover_url;
  const shotMap = new Map(shots.map((shot) => [shot.id, shot]));
  const timeline = saved?.shots.length ? saved.shots : shots.map((shot) => ({
    id: shot.id, duration: shot.duration_sec, video_task: shot.active_video_task_id,
  }));
  let start = 0;
  const filmShots: FilmShot[] = timeline.map((item, index) => {
    const shot = shotMap.get(item.id);
    const end = start + item.duration;
    const result = {
      id: item.id, start, end,
      title: shot?.title || `镜头 ${index + 1}`,
      image: shot?.keyframe_url || shot?.ref_url || null,
      task: shot?.video_versions.find((task) => task.id === item.video_task),
    };
    start = end;
    return result;
  });
  const includesEndCard = saved?.includes_end_card ?? (data.preview_stale || data.preview?.id !== preview.id ? null : data.end_card_seconds > 0);
  return (
    <>
      <PageHeading title={project.title} icon={Clapperboard} status={<Badge tone="ok">成片已就绪</Badge>}
        detail={filmDuration(preview.duration_sec ?? start + (includesEndCard ? data.end_card_seconds : 0), includesEndCard, ratio)}
        actions={<Button variant="outline" onClick={() => document.getElementById("publish-heading")?.focus()}>前往发布助手 <ArrowRight className="size-4" /></Button>} />
      <div className="film-layout film-reveal">
        <div className="min-w-0">
          <FilmPlayer preview={preview} ratio={ratio} poster={cover ?? filmShots.find((shot) => shot.image)?.image ?? data.images[0]?.url} shots={filmShots} updating={updating} />
          {(data.preview_stale || failed) && !updating && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl bg-accent-soft p-3 text-sm">
            <span>{failed ? "预览更新失败，仍可查看上一版。" : "作品已修改，可以更新预览。"}</span>
            <Button size="sm" loading={refresh.isPending} onClick={() => refresh.mutate(undefined)}>{failed ? "重新合成" : "更新预览"}</Button>
          </div>}
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            <Button size="sm" variant="outline" icon={<Clapperboard className="size-4" />} onClick={() => navigate(`/p/${project.id}?step=5`)}>进入导演模式精修</Button>
            <Button size="sm" variant="outline" icon={<Save className="size-4" />} loading={save.isPending} onClick={() => save.mutate()}>存为我的模板</Button>
            <Button size="sm" variant="ghost" icon={<ArrowRight className="size-4" />} loading={reuse.isPending} onClick={() => reuse.mutate()}>换个商品再做一条</Button>
          </div>
        </div>
        <PublishAssistant data={data} />
      </div>
    </>
  );
}

export default function Production() {
  const { id = "" } = useParams();
  const { data, isPending, error, refetch } = useProject(id);
  const { preview, saved, isPending: checkingFinished } = useFinishedPreview(data);
  if (!data) return <main className="app-width studio-page py-8">{isPending ? <p className="studio-message" role="status"><Spinner /> 正在加载作品…</p> : <div className="studio-message"><p>加载失败 · {errMsg(error)}</p><Button size="sm" variant="outline" onClick={() => void refetch()}>重试</Button></div>}</main>;
  const latest = data.preview;
  const lookingUp = !preview && !!latest && checkingFinished;
  const shooting = data.project.production.status === "running" || !!data.project.autopilot?.error || latest?.status === "failed" || latest?.status === "pending" || latest?.status === "rendering";
  return <main className="app-width studio-page pb-18">
    {preview ? <FinishedFilm key={id} data={data} preview={preview} saved={saved} /> :
      lookingUp ? <p className="studio-message mt-6" role="status"><Spinner /> 正在查找成片…</p> :
      shooting ? <Shooting data={data} /> :
      <PageHeading title={data.project.title} icon={Clapperboard}
        actions={<Link className="studio-primary-link" to={`/p/${id}`}><WandSparkles className="size-4" />打开导演模式，继续这条短片</Link>} />}
  </main>;
}
