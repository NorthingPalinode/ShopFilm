import clsx from "clsx";
import { AlertTriangle, Check, Clapperboard, WandSparkles } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { DirectorJournal } from "../components/DirectorJournal";
import { StyleBibleButton } from "../components/StyleBibleBar";
import { Badge, Button, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useProject, useProjectAction } from "../lib/hooks";
import { STEPS } from "../lib/production";
import type { ProjectState } from "../lib/types";
import Step1Input from "../steps/Step1Input";
import Step2Concepts from "../steps/Step2Concepts";
import Step3Storyboard from "../steps/Step3Storyboard";
import Step4Generate from "../steps/Step4Generate";
import Step5Edit from "../steps/Step5Edit";

function maxStep(data: ProjectState): number {
  if (data.shots.some((shot) => shot.active_video_task_id) || data.preview) return 5;
  if (data.shots.some((shot) => shot.video_versions.length)) return 4;
  if (data.shots.length) return 3;
  return data.brief.is_locked ? 2 : 1;
}

export default function Workspace() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { data, isPending, error } = useProject(id);
  const go = (step: number) => setParams({ step: String(step) });
  const autopilot = useProjectAction(id, () => api.autopilot(id));
  if (!data) return <main className="app-width py-8">{isPending ? <Spinner /> : <p className="text-danger">加载失败 · {error?.message}</p>}</main>;

  const reach = maxStep(data);
  const active = Math.max(1, Math.min(Number(params.get("step")) || reach, reach));
  return (
    <main className="app-width pb-20">
      <div className="page-head flex flex-wrap items-center gap-3">
        <h1>{data.project.title}</h1>
        <Badge tone="brew"><Clapperboard className="size-3.5" /> 导演模式</Badge>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {active >= 2 && data.style_bible && <StyleBibleButton style={data.style_bible} />}
          {data.preview?.status === "succeeded" && <Link to={`/film/${id}`} className="text-sm text-secondary underline">成片与发布</Link>}
        </div>
      </div>
      <nav aria-label="导演步骤" className="mb-7 flex items-center gap-2 overflow-x-auto px-0.5 py-1 scrollbar-thin">
        {STEPS.map((label, i) => {
          const step = i + 1;
          return <button key={label} disabled={step > reach} aria-current={step === active ? "step" : undefined} onClick={() => go(step)} className={clsx(
            "flex shrink-0 items-center gap-2 rounded-full border border-border-warm px-3 py-1.5 text-sm",
            step === active ? "border-coffee bg-coffee text-on-coffee" : step < reach ? "bg-success-soft text-success" : "bg-surface text-secondary",
            step > reach && "opacity-55",
          )}>
            <span className="grid size-5 place-items-center rounded-full border border-current text-[11px]">{step < active ? <Check className="size-3" /> : step}</span>{label}
          </button>;
        })}
      </nav>
      {data.project.autopilot?.error && <p className="mb-4 flex gap-2 rounded-xl bg-accent-soft p-3 text-sm text-danger"><AlertTriangle className="size-4" />{data.project.autopilot.error}</p>}
      {data.project.autopilot?.running && <Link className="mb-4 inline-flex rounded-xl bg-accent-soft p-3 text-sm underline" to={`/film/${id}`}>打开拍摄进度</Link>}

      {active === 1 && <Step1Input key={id} data={data} onNext={() => go(2)} />}
      {active === 2 && <Step2Concepts key={id} data={data} onNext={() => go(3)} />}
      {active === 3 && <Step3Storyboard key={id} data={data} onNext={() => go(4)} />}
      {active === 4 && <Step4Generate key={id} data={data} onNext={() => go(5)} />}
      {active === 5 && <Step5Edit key={id} data={data} />}
      {active < 4 && <Button className="mt-5" size="sm" variant="ghost" icon={<WandSparkles className="size-4" />} loading={autopilot.isPending || !!data.project.autopilot?.running} disabled={!data.brief.raw_prompt && !data.brief.name} onClick={() => autopilot.mutate(undefined)}>一键出片</Button>}
      {active !== 3 && <DirectorJournal entries={data.project.journal ?? []} live={!!data.project.autopilot?.running} />}
    </main>
  );
}
