import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, BookOpenText, Check, CheckCircle2, ChevronRight, Clapperboard, Clock, Copy, Download, Film, QrCode, Save, WandSparkles } from "lucide-react";
import QRCode from "qrcode";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, errMsg, Spinner, toast } from "../components/ui";
import { api } from "../lib/api";
import { useProject, useProjectAction } from "../lib/hooks";
import { timeRange } from "../lib/production";
import type { ProjectState, Shot } from "../lib/types";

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
      <div className="page-head flex flex-wrap items-center gap-3">
        <h1>{project.title}</h1><Badge tone={error ? "bad" : "warn"}>{error ? "需要处理" : "拍摄中"}</Badge>
        <p className="w-full !mt-0">{model}</p>
      </div>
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
                <div className="relative grid aspect-[9/14] place-items-center overflow-hidden bg-subtle">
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
        <h2 className="mb-3 flex items-center gap-2 text-xl font-extrabold"><BookOpenText className="size-5" />导演手记</h2>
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

function PublishAssistant({ data }: { data: ProjectState }) {
  const { project, export: job } = data;
  const [platform, setPlatform] = useState<"douyin" | "xiaohongshu">("douyin");
  const [titleIndex, setTitleIndex] = useState(0);
  const [checked, setChecked] = useState(false);
  const [qr, setQr] = useState<{ url: string; image: string }>();
  const generate = useProjectAction(project.id, () => api.publishPack(project.id));
  const exportFilm = useProjectAction(project.id, () => api.export(project.id, { appearance: checked, facts_confirmed: checked }));
  const checklist = useQuery({ queryKey: ["checklist", project.id, project.updated_at], queryFn: () => api.checklist(project.id) });
  const share = useMutation({
    mutationFn: async () => {
      const { url } = await api.shareFilm(project.id);
      return { url, image: await QRCode.toDataURL(url, { width: 144, margin: 2 }) };
    },
    onSuccess: setQr,
    onError: (error) => toast(errMsg(error)),
  });
  const dual = project.publish_pack && "douyin" in project.publish_pack ? project.publish_pack : null;
  const pack = dual?.[platform];
  const title = pack?.titles[titleIndex] ?? "";
  const tags = pack?.hashtags.map((tag) => "#" + tag).join(" ") ?? "";
  const fullCopy = [title, pack?.body, tags].filter(Boolean).join("\n\n");
  const ratio = platform === "douyin" ? "9:16" : "3:4";
  const blocking = checklist.data?.items.filter((item) => item.blocking && !item.ok) ?? [];
  const exporting = job?.status === "pending" || job?.status === "rendering";
  const download = job?.status === "succeeded" && job.signature === data.preview?.signature;
  return (
    <Card className="self-start p-4 sm:p-6">
      <h2 id="publish-heading" tabIndex={-1} className="section-title mb-3">发布助手</h2>
      <div className="mb-4 flex gap-5 border-b border-border-warm" aria-label="发布平台">
        {(["douyin", "xiaohongshu"] as const).map((key) => <button key={key} aria-pressed={key === platform} className={`border-b-[3px] px-2 pb-2 font-semibold ${key === platform ? "border-coffee text-ink" : "border-transparent text-muted"}`} onClick={() => { setPlatform(key); setTitleIndex(0); }}>{key === "douyin" ? "抖音" : "小红书"}</button>)}
      </div>
      {pack ? (
        <>
          {project.publish_stale && <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-accent-soft p-3 text-sm"><span>作品已修改，请更新发布文案。</span><Button size="sm" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>更新文案</Button></div>}
          <section>
            <h3 className="mb-1 text-sm font-semibold">标题</h3>
            <div className="flex min-w-0 items-center gap-2 rounded-xl border border-border-warm bg-canvas p-2.5">
              <p className="min-w-0 flex-1 break-words font-medium">{title}</p>
              <Button size="sm" variant="outline" icon={<Copy className="size-3.5" />} onClick={() => void copyText(title)}>复制</Button>
            </div>
            <button className="mt-1.5 flex items-center gap-1 text-left text-sm text-secondary hover:underline" onClick={() => setTitleIndex((titleIndex + 1) % pack.titles.length)}>
              换一个 <ChevronRight className="size-4" /> <span className="line-clamp-1">{pack.titles[(titleIndex + 1) % pack.titles.length]}</span>
            </button>
          </section>
          <section className="mt-4">
            <div className="mb-1 flex items-center justify-between"><h3 className="text-sm font-semibold">发布文案</h3><Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => void copyText([pack.body, tags].join("\n\n"))}>复制</Button></div>
            <div className="rounded-xl border border-border-warm bg-canvas p-3"><p className="whitespace-pre-wrap break-words">{pack.body}</p><p className="mt-2 break-words text-sm text-secondary">{tags}</p></div>
          </section>
          <div className="my-4 grid gap-3 sm:grid-cols-2">
            <div className="flex items-center gap-3 rounded-xl border border-border-warm p-3">
              {pack.cover_url && <img className="w-13 shrink-0 rounded-md object-cover" style={{ aspectRatio: ratio.replace(":", "/") }} src={pack.cover_url} alt={`${ratio} 封面`} />}
              <div><b className="text-sm">{platform === "douyin" ? "抖音" : "小红书"}封面 · {ratio}</b>{pack.cover_url && <a href={pack.cover_url} download className="mt-1 block text-sm underline">下载封面</a>}</div>
            </div>
            <div className="rounded-xl border border-border-warm p-3">
              {qr ? <a href={qr.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-2 text-sm"><img src={qr.image} className="size-20 shrink-0 rounded" alt="手机分享二维码" />手机扫码打开</a> :
                <Button size="sm" variant="ghost" loading={share.isPending} disabled={project.publish_stale} icon={<QrCode className="size-4" />} onClick={() => share.mutate()}>手机扫码打开</Button>}
              <p className="mt-1 text-xs text-muted">手机与电脑使用同一局域网</p>
            </div>
          </div>
        </>
      ) : <Button className="mb-4" size="sm" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>生成双平台发布文案</Button>}
      <label className="flex items-start gap-2 rounded-xl bg-subtle p-3 text-sm">
        <input type="checkbox" className="mt-1 accent-coffee" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        <span>商品价格与活动已核对，商品外观与实物一致</span>
      </label>
      {checklist.data?.items.some((item) => item.key === "ad_law" && item.ok) && <p className="mt-2 flex items-center gap-1 text-sm text-success"><CheckCircle2 className="size-4" />已通过极限词检查</p>}
      {blocking.length > 0 && <ul className="mt-2 space-y-1 text-sm text-danger">{blocking.map((item) => <li key={item.key}>{item.detail || item.label}</li>)}</ul>}
      {job?.status === "failed" && <p className="mt-2 text-sm text-danger">导出失败 · {job.error}</p>}
      <div className="mt-4 flex flex-wrap gap-2">
        {download ? <a className="inline-flex h-10 items-center gap-2 rounded-xl bg-coffee px-4 text-sm font-semibold text-on-coffee" href={api.downloadUrl(job.id)}><Download className="size-4" /> 下载成片</a> :
          <Button loading={exportFilm.isPending || exporting} disabled={!checked || !checklist.data || blocking.length > 0 || data.preview_stale} icon={<Download className="size-4" />} onClick={() => exportFilm.mutate(undefined)}>{exporting ? "正在导出" : "下载成片"}</Button>}
        <Button variant="outline" disabled={!pack || project.publish_stale} icon={<Copy className="size-4" />} onClick={() => void copyText(fullCopy)}>复制文案</Button>
      </div>
    </Card>
  );
}

function FinishedFilm({ data }: { data: ProjectState }) {
  const { project, preview, shots } = data;
  const player = useRef<HTMLVideoElement>(null);
  const navigate = useNavigate();
  const client = useQueryClient();
  const reuse = useMutation({ mutationFn: () => api.reuseProject(project.id), onSuccess: ({ id }) => navigate(`/?reuse=${id}`), onError: (error) => toast(errMsg(error)) });
  const save = useMutation({ mutationFn: () => api.saveTemplate(project.id), onSuccess: () => { void client.invalidateQueries({ queryKey: ["templates"] }); toast("已存为我的模板", "info"); }, onError: (error) => toast(errMsg(error)) });
  const refresh = useProjectAction(project.id, () => api.preview(project.id));
  function seek(shot: Shot) {
    if (player.current) player.current.currentTime = shot.start;
  }
  return (
    <>
      <div className="page-head flex flex-wrap items-center gap-2">
        <h1>{project.title}</h1><Badge tone="ok">成片已就绪</Badge>
        <div className="flex w-full flex-wrap items-center gap-3">
          <span className="font-mono text-secondary">{preview?.duration_sec ?? data.total_duration} 秒 · 9:16</span>
          <button className="studio-text-action ml-auto" onClick={() => document.getElementById("publish-heading")?.focus()}>前往发布助手 <ArrowRight className="size-4" /></button>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-[minmax(0,.74fr)_minmax(0,1.26fr)] lg:gap-6">
        <div className="min-w-0">
          <video ref={player} src={preview?.url ?? undefined} poster={shots[0]?.keyframe_url ?? undefined} controls playsInline preload="metadata" className="mx-auto aspect-[9/16] w-full max-w-[188px] rounded-lg bg-ink object-contain sm:max-w-[250px] xl:max-w-[300px]" aria-label="成片预览" />
          {data.preview_stale && <div className="mx-auto mt-3 flex max-w-[390px] flex-wrap items-center justify-between gap-2 rounded-xl bg-accent-soft p-3 text-sm"><span>作品已修改，预览可以更新。</span><Button size="sm" loading={refresh.isPending} onClick={() => refresh.mutate(undefined)}>更新预览</Button></div>}
          <div aria-label="镜头缩略图" className="mx-auto mt-3 flex max-w-[390px] gap-2 overflow-x-auto py-1 scrollbar-thin">
            {shots.map((shot, i) => <button key={shot.id} title={shot.title} aria-label={`跳到镜头 ${i + 1} · ${shot.title}`} onClick={() => seek(shot)} className="grid h-[70px] w-12 shrink-0 place-items-center overflow-hidden rounded-md border border-border-warm bg-subtle text-muted">
              {shot.keyframe_url ? <img src={shot.keyframe_url} alt="" className="size-full object-cover" /> : <Film className="size-5" />}
            </button>)}
          </div>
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
  if (!data) return <main className="app-width py-8">{isPending ? <p className="studio-message" role="status"><Spinner /> 正在加载作品…</p> : <div className="studio-message"><p>加载失败 · {errMsg(error)}</p><Button size="sm" variant="outline" onClick={() => void refetch()}>重试</Button></div>}</main>;
  const ready = !data.project.autopilot?.running && data.preview?.status === "succeeded";
  const shooting = data.project.production.status === "running" || !!data.project.autopilot?.error || data.preview?.status === "failed";
  return <main className="app-width pb-18">
    {ready ? <FinishedFilm data={data} /> : shooting ? <Shooting data={data} /> :
      <div className="page-head"><h1>{data.project.title}</h1><Link className="mt-3 inline-flex items-center gap-2 text-secondary underline" to={`/p/${id}`}><WandSparkles className="size-4" />打开导演模式，继续这条短片</Link></div>}
  </main>;
}
