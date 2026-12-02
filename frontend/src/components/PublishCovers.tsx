import { Download, Maximize2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { PublishPack } from "../lib/types";

type Cover = { url: string; ratio: string; title: string; width: string };

export function PublishCovers({ pack, platform }: { pack: PublishPack; platform: "douyin" | "xiaohongshu" }) {
  const [ratio, name] = platform === "douyin" ? ["9:16", "抖音"] : ["3:4", "小红书"];
  const covers = [
    { url: pack.cover_url, ratio, title: `${name}封面`, width: "w-14" },
    { url: pack.landscape_cover_url, ratio: "16:9", title: "横版封面", width: "w-20" },
  ].filter((cover): cover is Cover => Boolean(cover.url));
  const [open, setOpen] = useState<Cover | null>(null);

  return <div className="flex min-w-0 flex-wrap gap-3">
    {covers.map((cover) => <div key={cover.ratio} className="flex min-w-0 items-center gap-2">
      <button type="button" className={`publish-cover-thumb ${cover.width}`} onClick={() => setOpen(cover)}
        aria-label={`放大查看${cover.title}`}>
        <img src={cover.url} alt={`${cover.title} · ${cover.ratio}`} />
        <span aria-hidden="true"><Maximize2 /></span>
      </button>
      <div className="text-xs">
        <b className="block">{cover.title}</b>
        <a href={cover.url} download className="mt-1 block text-coffee underline">下载 {cover.ratio}</a>
      </div>
    </div>)}
    {open && <CoverViewer cover={open} onClose={() => setOpen(null)} />}
  </div>;
}

function CoverViewer({ cover, onClose }: { cover: Cover; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (ref.current && !ref.current.open) ref.current.showModal();
  }, []);

  return <dialog ref={ref} className="cover-viewer" aria-label={`${cover.title} · ${cover.ratio}`} onClose={onClose}
    onClick={(event) => { if (event.target === event.currentTarget) ref.current?.close(); }}>
    <div className="cover-viewer-bar">
      <b>{cover.title} <small>{cover.ratio}</small></b>
      <a href={cover.url} download><Download aria-hidden="true" />下载</a>
      <button type="button" aria-label="关闭" onClick={() => ref.current?.close()}><X aria-hidden="true" /></button>
    </div>
    <img src={cover.url} alt={`${cover.title} · ${cover.ratio}`} data-wide={cover.ratio === "16:9"} />
  </dialog>;
}
