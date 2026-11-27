import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Film, Info, Plus, SlidersHorizontal, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { Brand } from "../components/Brand";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { Badge, Button, Card, errMsg, toast } from "../components/ui";
import { api } from "../lib/api";

const STAGE: Record<string, string> = {
  input: "商品输入",
  concept: "创意方案",
  storyboard: "分镜审核",
  generating: "视频生成中",
  editing: "预览修改",
  exported: "已导出",
};

export default function Home() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [about, setAbout] = useState(false);
  const [modelsOpen, setModelsOpen] = useState(false);
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });

  const create = useMutation({
    mutationFn: api.createProject,
    onSuccess: (r) => nav(`/p/${r.id}`),
    onError: (e) => toast(errMsg(e)),
  });
  const demo = useMutation({
    mutationFn: async () => {
      const { id } = await api.createDemo();
      await api.analyze(id);
      return id;
    },
    onSuccess: (id) => nav(`/p/${id}`),
    onError: (e) => toast(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: api.deleteProject,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });

  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Brand />
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" icon={<SlidersHorizontal className="size-4" />} onClick={() => setModelsOpen(true)}>
            模型配置
          </Button>
          <Button variant="ghost" size="sm" icon={<Info className="size-4" />} onClick={() => setAbout(true)}>
            模型与素材说明
          </Button>
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-6 pb-10 pt-8">
        <div className="relative overflow-hidden rounded-3xl border border-line bg-gradient-to-br from-white via-cream to-oat px-8 py-14 shadow-card md:px-14">
          <div className="absolute -right-16 -top-16 size-72 rounded-full bg-caramel/10 blur-2xl" />
          <div className="absolute -bottom-24 right-40 size-72 rounded-full bg-ai/5 blur-2xl" />
          <Badge tone="ai" className="mb-5">
            <Sparkles className="size-3" /> 面向小店老板的 AI 视频导演
          </Badge>
          <h1 className="max-w-2xl text-4xl font-bold leading-tight tracking-tight text-brew md:text-5xl">
            让每个小店，
            <br />
            都拥有自己的 AI 导演
          </h1>
          <p className="mt-5 max-w-xl text-[15px] leading-relaxed text-brew-soft">
            上传商品照片，说一句你的宣传想法。导演帮你出创意、画分镜、拍镜头、配字幕——每一步你都看得懂、能把关、可以改。
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button size="lg" icon={<Plus className="size-4" />} loading={create.isPending} onClick={() => create.mutate()}>
              开始创作
            </Button>
            <Button size="lg" variant="outline" icon={<Sparkles className="size-4 text-ai" />} loading={demo.isPending} onClick={() => demo.mutate()}>
              {demo.isPending ? "AI 正在识别示例商品…" : "一键体验：桂花燕麦拿铁示例"}
            </Button>
          </div>
          <div className="mt-10 flex flex-wrap gap-x-8 gap-y-2 text-[13px] text-muted">
            <span>① 传图 + 一句话</span>
            <span>② 确认创意</span>
            <span>③ 审核分镜首帧</span>
            <span>④ 生成视频</span>
            <span>⑤ 预览、单镜重拍、导出</span>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-6 pb-16">
        <h2 className="mb-4 flex items-center gap-2 text-base font-semibold text-brew">
          <Film className="size-4" /> 我的作品
        </h2>
        {projects.data?.length ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {projects.data.map((p) => (
              <Card key={p.id} className="group overflow-hidden transition hover:-translate-y-0.5 hover:shadow-lg">
                <button className="block w-full text-left" onClick={() => nav(`/p/${p.id}`)}>
                  <div className="aspect-[4/3] bg-oat">
                    {p.thumb && <img src={p.thumb} className="size-full object-cover" alt="" />}
                  </div>
                  <div className="p-3.5">
                    <div className="truncate text-sm font-semibold text-brew">{p.title}</div>
                    <div className="mt-1.5 flex items-center justify-between text-[12px] text-muted">
                      <span className="flex items-center gap-1">
                        <Clock className="size-3" />
                        {p.updated_at ? new Date(p.updated_at).toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }) : ""}
                      </span>
                      <Badge tone={p.stage === "exported" ? "ok" : "neutral"}>{STAGE[p.stage] ?? p.stage}</Badge>
                    </div>
                  </div>
                </button>
                <div className="flex justify-end border-t border-line px-2 py-1 opacity-0 transition group-hover:opacity-100">
                  <Button
                    variant="danger"
                    size="sm"
                    icon={<Trash2 className="size-3.5" />}
                    onClick={() => {
                      if (window.confirm(`删除「${p.title}」？`)) del.mutate(p.id);
                    }}
                  >
                    删除
                  </Button>
                </div>
              </Card>
            ))}
          </div>
        ) : (
          <Card className="p-10 text-center text-sm text-muted">{projects.isLoading ? "加载中…" : "还没有作品，从上面的示例开始体验吧"}</Card>
        )}
      </section>
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
    </div>
  );
}
