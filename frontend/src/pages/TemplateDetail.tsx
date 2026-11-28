import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Clapperboard, Music, Palette as PaletteIcon, Type } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Badge, Card, Palette, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { goalLabel } from "../lib/production";

export default function TemplateDetail() {
  const { id } = useParams();
  const catalog = useQuery({ queryKey: ["templates"], queryFn: api.templates });
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm });
  const voices = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const template = catalog.data?.find((item) => item.id === id);
  const track = bgm.data?.find((item) => item.id === template?.bgm_id);
  const voice = voices.data?.voices.find((item) => item.key === template?.voice_key);
  const step = template ? template.duration / template.shot_count : 0;
  return <main className="app-width pb-18">
    <Link to="/" className="mt-7 mb-5 inline-flex items-center gap-2 text-secondary hover:underline"><ArrowLeft className="size-4" /> 返回模板</Link>
    {template ? <div className="grid items-start gap-6 lg:grid-cols-[340px_minmax(0,1fr)] lg:gap-12">
      <figure className="relative mx-auto aspect-[9/16] w-full max-w-[340px] overflow-hidden rounded-lg bg-subtle shadow-popover">
        {template.cover_url && <img className="size-full object-cover" src={template.cover_url} alt={`${template.title}风格预览`} />}
        <figcaption className="absolute right-3 bottom-3 rounded-full bg-ink/80 px-3 py-1 text-sm text-on-coffee">风格预览</figcaption>
      </figure>
      <div>
        <h1 className="text-[31px] leading-tight font-black sm:text-[38px]">{template.title}</h1>
        <p className="mt-3 text-[17px] text-secondary">{template.description}</p>
        <div className="my-4 flex flex-wrap gap-2">
          <Badge>适合 · {template.category}</Badge><Badge>场景 · {goalLabel(template.goal)}</Badge>
          <Badge>{template.shot_count} 个镜头 · 约 {template.duration} 秒</Badge><Badge>节奏 · {template.style_bible.pace}</Badge>
          {template.mine && <Badge tone="brew">我的</Badge>}
        </div>
        <Card className="p-4">
          <h2 className="mb-3 flex items-center gap-2 text-base font-bold"><Clapperboard className="size-4" /> 镜头结构</h2>
          <ol className="grid grid-cols-2 gap-2 md:grid-cols-4">{template.shots.map((shot, index) => <li className="min-w-0 rounded-xl bg-subtle p-2.5 text-sm" key={index}>
            <b className="block">{String(index + 1).padStart(2, "0")} {shot.name}</b>
            <small className="text-secondary">{Math.round(index * step)}–{Math.round((index + 1) * step)} 秒</small>
          </li>)}</ol>
        </Card>
        <div className="my-4 grid gap-2 sm:grid-cols-3">
          <Card className="p-3"><b className="flex items-center gap-1 text-sm"><Music className="size-4" /> 背景音乐</b><p className="mt-1">{track?.title ?? "随模板配乐"}</p><small className="text-muted">{track ? `${track.author} · ${track.license}` : "可在导演模式调整"}</small></Card>
          <Card className="p-3"><b className="flex items-center gap-1 text-sm"><Type className="size-4" /> 字幕样式</b><p className="mt-1">{template.subtitle_name}</p>{voice && <small className="text-muted">推荐配音 · {voice.name.split(" · ").at(-1)}</small>}</Card>
          <Card className="p-3"><b className="mb-2 flex items-center gap-1 text-sm"><PaletteIcon className="size-4" /> 画面配色</b><Palette colors={template.style_bible.palette} size={22} /></Card>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link to={`/?template=${template.id}`} className="inline-flex h-12 items-center gap-2 rounded-xl bg-coffee px-4 font-semibold text-on-coffee hover:bg-coffee-hover">用这个模板出片 <ArrowRight className="size-4" /></Link>
          <Link to="/" className="text-sm text-secondary underline">再看看别的</Link>
        </div>
        <p className="mt-3 text-sm text-muted">商品以你上传的照片和确认过的事实为准。模板决定镜头、音乐和字幕。</p>
      </div>
    </div> : catalog.isPending ? <Spinner /> : <p className="text-danger">{catalog.isError ? "模板加载失败" : "模板不存在"}</p>}
  </main>;
}
