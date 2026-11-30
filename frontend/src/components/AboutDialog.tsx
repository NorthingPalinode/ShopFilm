import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Modal } from "./ui";

const LABELS: Record<string, string> = {
  llm: "创意与文案",
  vlm: "识别商品照片",
  image: "制作开场画面",
  video: "拍摄视频",
  tts: "录制配音",
};

export function AboutDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const providers = useQuery({ queryKey: ["providers"], queryFn: api.providers, enabled: open });
  const models = useQuery({ queryKey: ["models"], queryFn: api.models, enabled: open });
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm, enabled: open });
  return (
    <Modal open={open} onClose={onClose} title="模型与素材来源说明">
      <p className="mb-4 text-sm leading-relaxed text-muted">
        这里列出各个环节使用的模型和短片素材来源。
        {import.meta.env.DEV && " 标记为 MOCK 的环节会生成带水印的测试素材。"}
      </p>
      <div className="divide-y divide-border-warm rounded-xl border border-border-warm">
        {Object.entries(providers.data ?? {}).filter(([, v]) => import.meta.env.DEV || !v.is_mock).map(([k, v]) => {
          const visual = k === "image" || k === "video" ? models.data?.slots[k].find((profile) => profile.id === v.profile_id) : undefined;
          return <div key={k} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
            <span className="text-coffee">{LABELS[k] ?? k}</span>
            <span className="flex items-center gap-2 text-right">
              <span className="rounded bg-canvas px-1.5 py-0.5 text-[12px] text-secondary">
                {visual?.label ?? (v.model || "未配置")}
              </span>
              {import.meta.env.DEV && v.is_mock && <Badge tone="mock">MOCK</Badge>}
            </span>
          </div>;
        })}
      </div>
      <h4 className="mb-2 mt-5 text-sm font-semibold text-coffee">内置素材</h4>
      <ul className="space-y-1.5 text-[13px] text-muted">
        {(bgm.data ?? []).map((b) => (
          <li key={b.id}>
            背景音乐「{b.title}」— {b.license}
            {b.source_url && <> · <a className="underline" href={b.source_url} target="_blank" rel="noreferrer">原曲</a></>}
          </li>
        ))}
        <li>发布时请保留曲名、作者和<a className="underline" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">授权链接</a>。</li>
        <li>字体：Noto Sans SC（SIL Open Font License 1.1）</li>
        <li>口播写作与声音处理参考开源项目 syydaniel/kaikou（MIT）</li>
        <li>每次生成的文案、画面、配音和成片都会存档。</li>
        <li>画面上的商品名、价格和活动信息来自你核对过的商品资料。</li>
      </ul>
    </Modal>
  );
}
