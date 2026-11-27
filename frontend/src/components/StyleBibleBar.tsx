import { BookOpen } from "lucide-react";
import type { StyleBible } from "../lib/types";
import { Palette } from "./ui";

export function StyleBibleBar({ style }: { style: StyleBible }) {
  return (
    <div className="mx-auto mt-4 max-w-[1400px] px-6">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-line bg-white/70 px-4 py-2.5 text-[12px] text-brew-soft">
        <span className="flex items-center gap-1.5 font-semibold text-brew">
          <BookOpen className="size-3.5" /> Style Bible 风格规范
        </span>
        <Palette colors={style.palette} />
        <span>情绪：{style.mood}</span>
        <span>节奏：{style.pace}</span>
        <span className="hidden truncate md:inline" title={style.lighting}>
          光影：{style.lighting}
        </span>
        <span className="ml-auto text-muted">所有首帧与视频镜头自动遵循此规范</span>
      </div>
    </div>
  );
}
