import { ArrowRight, CheckCircle2, Film } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { goalLabel, projectUrl, STEPS } from "../lib/production";
import type { ProjectSummary } from "../lib/types";

export function WorksCard({ project, actions }: { project: ProjectSummary; actions?: ReactNode }) {
  return (
    <article className="overflow-hidden rounded-lg border border-border-warm bg-surface shadow-card hover:border-strong">
      <Link to={projectUrl(project)} className="flex min-w-0 items-center gap-3.5 p-3.5">
        <div className="grid h-[104px] w-[74px] shrink-0 place-items-center overflow-hidden rounded-xl bg-subtle text-muted xl:h-[116px] xl:w-[92px]">
          {project.thumb ? <img src={project.thumb} className="size-full object-cover" alt="" /> : <Film className="size-6" />}
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-[18px] font-extrabold">{project.title}</h3>
          <div className="mt-1 flex flex-wrap gap-x-1 text-[12px] text-secondary">
            {[project.category || "商品待填写", goalLabel(project.campaign_goal), project.status === "done" ? `${project.duration} 秒` : "双平台"].map((label, index) => <span key={index}>{index > 0 && " | "}{label}</span>)}
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-x-1.5 border-t border-border-warm pt-2.5 text-[12.5px] text-muted">
            {project.status === "running" ? <><span className="size-2 rounded-full bg-warning" /><b className="text-warning">拍摄中</b><span>{project.progress}% · {STEPS[project.step - 1]}</span></> :
              project.status === "done" ? <><CheckCircle2 className="size-3.5 text-success" /><b className="text-success">已完成</b><span>双平台 · 9:16</span></> :
                <><b className="text-secondary">待继续</b><span>停在第 {project.step} 步 · {STEPS[project.step - 1]}</span></>}
          </div>
          {project.status === "running" && <progress aria-label="拍摄进度" className="work-progress mt-2 h-1 w-full" max={100} value={project.progress} />}
        </div>
        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-subtle text-secondary"><ArrowRight className="size-4" /></span>
      </Link>
      {actions && <div className="flex flex-wrap items-center justify-end gap-1 border-t border-border-warm px-2.5 py-2">{actions}</div>}
    </article>
  );
}
