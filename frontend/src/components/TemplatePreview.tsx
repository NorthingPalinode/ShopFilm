import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRight, Clapperboard, Film, Music, Palette as PaletteIcon, Type, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { DEFAULT_ASPECT_RATIO, goalLabel, templateCover } from "../lib/production";
import type { AspectRatio, FilmTemplate } from "../lib/types";
import { AspectRatioControl } from "./AspectRatioControl";
import { Badge, Button, Palette } from "./ui";

export function TemplatePreview({ template, ratio, onRatioChange, headingId, dialog = false, children }: {
  template: FilmTemplate;
  ratio: AspectRatio;
  onRatioChange: (value: AspectRatio) => void;
  headingId?: string;
  dialog?: boolean;
  children: ReactNode;
}) {
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm });
  const voices = useQuery({ queryKey: ["voices"], queryFn: api.voices });
  const track = bgm.data?.find((item) => item.id === template.bgm_id);
  const voice = voices.data?.voices.find((item) => item.key === template.voice_key);
  const cover = templateCover(template, ratio);
  const step = template.duration / Math.max(1, template.shot_count);
  const Heading = dialog ? "h2" : "h1";
  const SectionHeading = dialog ? "h3" : "h2";

  return <div className={clsx("template-preview", !dialog && "template-detail-panel")} data-wide={ratio === "16:9"}>
    <div className="template-preview-intro">
      <p className="mb-1.5 text-sm text-muted">{template.category} · {goalLabel(template.goal)}</p>
      <Heading id={headingId} className="section-title">{template.title}</Heading>
      <p className="mt-2 text-secondary">{template.description}</p>
      <div className="my-3 flex flex-wrap gap-2">
        <Badge>{template.shot_count} 镜 · 约 {template.duration} 秒</Badge>
        <Badge>{template.style_bible.pace}</Badge>
        {template.mine && <Badge tone="brew">我的模板</Badge>}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <AspectRatioControl value={ratio} onChange={onRatioChange} />
        {children}
      </div>
    </div>
    <figure className={clsx("template-preview-cover", dialog && "min-[651px]:mt-10")}>
      {cover && <img src={cover} className="template-preview-ambient" alt="" aria-hidden="true" />}
      <div className="template-preview-frame">
        {cover
          ? <img key={cover} src={cover} data-custom={template.mine} alt={`${template.title}封面`} />
          : <Film className="size-8 text-muted" aria-label="暂无封面" />}
      </div>
    </figure>
    <div className="template-preview-facts">
      <SectionHeading className="studio-panel-title mb-2 flex items-center gap-2 text-lg font-bold"><Clapperboard className="size-4 text-coffee" />镜头结构</SectionHeading>
      <ol className="template-shot-list">{template.shots.map((shot, index) => <li key={index}>
        <b>{shot.name}</b>
        <small className="font-mono text-muted">{Math.round(index * step)}–{Math.round((index + 1) * step)} 秒</small>
      </li>)}</ol>
      <dl className="template-facts">
        <div><dt><Music className="size-4" /> 背景音乐</dt><dd>{track?.title ?? "随模板配乐"}</dd>{track && <dd className="text-xs text-muted">{track.author} · {track.license}</dd>}</div>
        <div><dt><Type className="size-4" /> 字幕与配音</dt><dd>{template.subtitle_name}</dd>{voice && <dd className="text-xs text-muted">{voice.name}</dd>}</div>
        <div><dt><PaletteIcon className="size-4" /> 画面配色</dt><dd className="py-1"><Palette colors={template.style_bible.palette} size={20} /></dd></div>
      </dl>
    </div>
  </div>;
}

export function TemplatePreviewDialog({ template, initialRatio, onDismiss, onUse }: {
  template: FilmTemplate;
  initialRatio?: AspectRatio;
  onDismiss: () => void;
  onUse: (template: FilmTemplate, ratio: AspectRatio) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const headingId = useId();
  const [ratio, setRatio] = useState(initialRatio ?? template.aspect_ratio ?? DEFAULT_ASPECT_RATIO);
  useEffect(() => {
    if (ref.current && !ref.current.open) ref.current.showModal();
  }, []);

  return <dialog ref={ref} className="template-dialog" aria-labelledby={headingId} onClose={onDismiss}>
    <button type="button" className="template-dialog-close z-10" aria-label="关闭模板详情" onClick={() => ref.current?.close()}>
      <X aria-hidden="true" className="size-5" />
    </button>
    <TemplatePreview template={template} ratio={ratio} onRatioChange={setRatio} headingId={headingId} dialog>
      <Button type="button" icon={<ArrowRight className="size-4" />} onClick={() => {
        ref.current?.close();
        onUse(template, ratio);
      }}>用这个模板</Button>
    </TemplatePreview>
  </dialog>;
}
