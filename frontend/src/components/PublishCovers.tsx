import type { PublishPack } from "../lib/types";

export function PublishCovers({ pack, platform }: { pack: PublishPack; platform: "douyin" | "xiaohongshu" }) {
  const [ratio, name] = platform === "douyin" ? ["9:16", "抖音"] : ["3:4", "小红书"];
  const covers = [
    { url: pack.cover_url, ratio, title: `${name}封面`, width: "w-14" },
    { url: pack.landscape_cover_url, ratio: "16:9", title: "横版封面", width: "w-20" },
  ];
  return <div className="flex min-w-0 flex-wrap gap-3">
    {covers.map((cover) => cover.url && <div key={cover.ratio} className="flex min-w-0 items-center gap-2">
      <img className={`${cover.width} shrink-0 rounded-md border border-border-warm`} src={cover.url} alt={`${cover.title} · ${cover.ratio}`} />
      <div className="text-xs">
        <b className="block">{cover.title}</b>
        <a href={cover.url} download className="mt-1 block text-coffee underline">下载 {cover.ratio}</a>
      </div>
    </div>)}
  </div>;
}
