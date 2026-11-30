import clsx from "clsx";
import { AlertTriangle, Check, Clapperboard, WandSparkles } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { DirectorJournal } from "../components/DirectorJournal";
import { StyleBibleButton } from "../components/StyleBibleBar";
import { Badge, Button, PageHeading, Spinner, errMsg } from "../components/ui";
import { api } from "../lib/api";
import { useProject, useProjectAction } from "../lib/hooks";
import { aspectLabel, STEPS } from "../lib/production";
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
  const { data, isPending, error, refetch } = useProject(id);
  const go = (step: number) => setParams({ step: String(step) });
  const autopilot = useProjectAction(id, () => api.autopilot(id));
  if (!data) return <main className="app-width studio-page py-8">{isPending ? <p className="studio-message" role="status"><Spinner /> 正在加载草稿…</p> : <div className="studio-message"><p>加载失败 · {errMsg(error)}</p><Button size="sm" variant="outline" onClick={() => void refetch()}>重试</Button></div>}</main>;

  const reach = maxStep(data);
  const active = Math.max(1, Math.min(Number(params.get("step")) || reach, reach));
  return (
    <main className="app-width studio-page pb-20">
      <PageHeading title={data.project.title} icon={Clapperboard} status={<Badge tone="brew">导演模式 · {aspectLabel(data.project.aspect_ratio)}</Badge>}
        actions={(active >= 2 && data.style_bible) || data.preview?.status === "succeeded" ? <>
          {active >= 2 && data.style_bible && <StyleBibleButton style={data.style_bible} />}
          {data.preview?.status === "succeeded" && <Link to={`/film/${id}`} className="studio-primary-link">成片与发布</Link>}
        </> : undefined} />
      <nav aria-label="导演步骤" className="director-steps scrollbar-thin">
        {STEPS.map((label, i) => {
          const step = i + 1;
          return <button key={label} disabled={step > reach} aria-current={step === active ? "step" : undefined} onClick={() => go(step)} className={clsx(step < reach && step !== active && "text-success")}>
            <span className="font-mono text-xs">{step < reach && step !== active ? <Check className="size-4" /> : String(step).padStart(2, "0")}</span>{label}
          </button>;
        })}
      </nav>
      {active === reach && reach < STEPS.length && <p className="mb-4 text-sm text-muted">完成「{STEPS[active - 1]}」后可以进入下一步。</p>}
      {data.project.autopilot?.error && <p className="mb-4 flex gap-2 rounded-md bg-accent-soft p-3 text-sm text-danger" role="alert"><AlertTriangle className="size-4" />{data.project.autopilot.error}</p>}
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
