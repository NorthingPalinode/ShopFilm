import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Badge, Modal } from "./ui";

const LABELS: Record<string, string> = {
  llm: "文案 / 创意 / 分镜（LLM）",
  vlm: "商品识图（多模态）",
  image: "分镜首帧生图",
  video: "视频生成（图生视频）",
  tts: "配音合成（TTS）",
};

export function AboutDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const providers = useQuery({ queryKey: ["providers"], queryFn: api.providers, enabled: open });
  const bgm = useQuery({ queryKey: ["bgm"], queryFn: api.bgm, enabled: open });
  return (
    <Modal open={open} onClose={onClose} title="模型与素材来源说明">
      <p className="mb-4 text-sm leading-relaxed text-muted">
        本页面实时读取服务端当前配置，如实展示每个环节实际调用的 AI 服务。标记为 MOCK 的环节仅用于开发调试，产物带 MOCK 水印，不作为参赛成片。
      </p>
      <div className="divide-y divide-line rounded-xl border border-line">
        {Object.entries(providers.data ?? {}).map(([k, v]) => (
          <div key={k} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
            <span className="text-brew">{LABELS[k] ?? k}</span>
            <span className="flex items-center gap-2 text-right">
              <code className="rounded bg-cream px-1.5 py-0.5 text-[12px] text-brew-soft">
                {v.provider} · {v.model || "未配置"}
              </code>
              {v.is_mock ? <Badge tone="mock">MOCK</Badge> : <Badge tone="ok">真实调用</Badge>}
            </span>
          </div>
        ))}
      </div>
      <h4 className="mb-2 mt-5 text-sm font-semibold text-brew">内置素材</h4>
      <ul className="space-y-1.5 text-[13px] text-muted">
        {(bgm.data ?? []).map((b) => (
          <li key={b.id}>
            背景音乐「{b.title}」— {b.author}，{b.license}
          </li>
        ))}
        <li>字体：Noto Sans SC（SIL Open Font License 1.1）</li>
        <li>示例商品图：开发阶段为程序绘制的占位图，提交前替换为本人拍摄的实拍图</li>
        <li>价格、商品名、促销信息均由后期贴片渲染，不由视频模型生成</li>
      </ul>
    </Modal>
  );
}
