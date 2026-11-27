import clsx from "clsx";
import { AlertTriangle, Check, Info, SlidersHorizontal, Sparkles, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { AboutDialog } from "../components/AboutDialog";
import { Brand } from "../components/Brand";
import { ModelSettingsModal } from "../components/ModelSettingsModal";
import { StyleBibleBar } from "../components/StyleBibleBar";
import { Button, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useProject, useProjectAction } from "../lib/hooks";
import type { ProjectState } from "../lib/types";
import Step1Input from "../steps/Step1Input";
import Step2Concepts from "../steps/Step2Concepts";
import Step3Storyboard from "../steps/Step3Storyboard";
import Step4Generate from "../steps/Step4Generate";
import Step5Edit from "../steps/Step5Edit";

const STEPS = ["商品与需求", "创意方案", "分镜与首帧", "生成视频", "预览修改导出"];

export function maxStep(d: ProjectState): number {
  if (d.shots.some((s) => s.active_video_task_id) || d.preview) return 5;
  if (d.shots.some((s) => s.video_versions.length)) return 4;
  if (d.shots.length) return 3;
  if (d.brief.is_locked) return 2;
  return 1;
}

export default function Workspace() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { data, isLoading, error } = useProject(id);
  const [about, setAbout] = useState(false);
  const [modelsOpen, setModelsOpen] = useState(false);
  const step = Number(params.get("step")) || 0;
  const go = (n: number) => setParams({ step: String(n) }, { replace: false });
  const autopilot = useProjectAction(id, () => api.autopilot(id));

  // first visit: jump to the furthest reachable step
  useEffect(() => {
    if (data && !step) setParams({ step: String(maxStep(data)) }, { replace: true });
  }, [data, step, setParams]);

  // when autopilot finishes, land on step 5
  const ap = data?.project.autopilot;
  const [apWasRunning, setApWasRunning] = useState(false);
  useEffect(() => {
    if (ap?.running) setApWasRunning(true);
    else if (apWasRunning) {
      setApWasRunning(false);
      if (data && !ap?.error) go(maxStep(data));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ap?.running]);

  if (isLoading || !data) {
    return (
      <div className="flex h-screen items-center justify-center text-muted">
        {error ? `加载失败：${(error as Error).message}` : <Spinner className="size-6" />}
      </div>
    );
  }

  const reach = maxStep(data);
  const cur = Math.min(step || reach, 5);
  const anyMock = Object.values(data.providers).some((p) => p.is_mock && p !== data.providers.tts);

  return (
    <div className="min-h-screen">
      {anyMock && (
        <div className="bg-ai-soft px-4 py-1.5 text-center text-[12px] text-ai">
          开发模式：部分环节为 MOCK（{Object.entries(data.providers).filter(([, v]) => v.is_mock).map(([k]) => k).join(" / ")}），产物带 MOCK 水印，仅用于联调，不作为参赛成片。
        </div>
      )}
      <header className="sticky top-0 z-30 border-b border-line bg-cream/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1400px] items-center gap-4 px-6 py-3">
          <Brand />
          <div className="mx-2 h-5 w-px bg-line" />
          <div className="min-w-0 flex-1 truncate text-sm font-medium text-brew-soft">{data.project.title}</div>
          <Button variant="outline" size="sm" icon={<SlidersHorizontal className="size-4" />} onClick={() => setModelsOpen(true)}>
            模型配置
          </Button>
          <Button variant="ghost" size="sm" icon={<Info className="size-4" />} onClick={() => setAbout(true)}>
            模型说明
          </Button>
          <Button
            variant="ai"
            size="sm"
            icon={<Wand2 className="size-4" />}
            loading={autopilot.isPending || !!ap?.running}
            disabled={!data.brief.raw_prompt && !data.brief.name}
            onClick={() => autopilot.mutate(undefined)}
            title="自动选推荐创意、自动通过首帧、直接生成成片；之后你仍可回到任一步修改"
          >
            一键导演
          </Button>
        </div>
        <nav className="mx-auto flex max-w-[1400px] items-center gap-1 overflow-x-auto px-6 pb-3 scrollbar-thin">
          {STEPS.map((label, i) => {
            const n = i + 1;
            const enabled = n <= reach;
            const done = n < reach;
            return (
              <div key={n} className="flex items-center">
                <button
                  disabled={!enabled}
                  onClick={() => go(n)}
                  className={clsx(
                    "flex items-center gap-2 rounded-full px-3 py-1.5 text-[13px] transition",
                    cur === n ? "bg-brew text-oat" : enabled ? "text-brew hover:bg-oat" : "text-muted/60",
                  )}
                >
                  <span
                    className={clsx(
                      "flex size-5 items-center justify-center rounded-full text-[11px] font-semibold",
                      cur === n ? "bg-oat text-brew" : done ? "bg-ok text-white" : "border border-current",
                    )}
                  >
                    {done && cur !== n ? <Check className="size-3" /> : n}
                  </span>
                  {label}
                </button>
                {n < 5 && <span className={clsx("mx-1 h-px w-6", n < reach ? "bg-ok/50" : "bg-line")} />}
              </div>
            );
          })}
        </nav>
      </header>

      {ap && (ap.running || ap.error) && (
        <div className={clsx("mx-auto mt-4 max-w-[1400px] px-6")}>
          <div
            className={clsx(
              "flex items-center gap-3 rounded-xl px-4 py-3 text-sm",
              ap.error ? "bg-red-50 text-bad" : "bg-ai-soft text-ai",
            )}
          >
            {ap.error ? <AlertTriangle className="size-4" /> : <Sparkles className="size-4 animate-pulse" />}
            <span className="font-medium">一键导演 · 第 {ap.step}/5 步</span>
            <span>{ap.error ?? ap.message}</span>
          </div>
        </div>
      )}

      {cur >= 2 && data.style_bible && <StyleBibleBar style={data.style_bible} />}

      <main className="mx-auto max-w-[1400px] px-6 py-6">
        {cur === 1 && <Step1Input data={data} onNext={() => go(2)} />}
        {cur === 2 && <Step2Concepts data={data} onNext={() => go(3)} />}
        {cur === 3 && <Step3Storyboard data={data} onNext={() => go(4)} />}
        {cur === 4 && <Step4Generate data={data} onNext={() => go(5)} />}
        {cur === 5 && <Step5Edit data={data} />}
      </main>
      <AboutDialog open={about} onClose={() => setAbout(false)} />
      <ModelSettingsModal open={modelsOpen} onClose={() => setModelsOpen(false)} />
    </div>
  );
}
