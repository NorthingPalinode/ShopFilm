import { ArrowRight, CheckCircle2, Film } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { fmtSec } from "../lib/hooks";
import { aspectLabel, goalLabel, projectUrl, STEPS } from "../lib/production";
import type { ProjectSummary } from "../lib/types";

export function WorksCard({ project, actions }: { project: ProjectSummary; actions?: ReactNode }) {
  return (
    <article className="studio-surface overflow-hidden border shadow-card">
      <Link to={projectUrl(project)} className="flex min-w-0 items-center gap-3 p-3 focus-visible:-outline-offset-2 sm:gap-4 sm:p-4">
        <div className="grid h-[98px] w-1/3 max-w-[148px] shrink-0 place-items-center overflow-hidden rounded-xl bg-subtle text-muted sm:h-[112px]">
          {project.thumb ? <img src={project.thumb} className="size-full object-cover" alt="" loading="lazy" /> : <Film className="size-6" />}
        </div>
        <div className="min-w-0 flex-1">
          <h2 title={project.title} className="studio-panel-title line-clamp-2 text-[17px] leading-snug font-extrabold wrap-anywhere sm:text-[20px]">{project.title}</h2>
          <div className="mt-1 flex flex-wrap gap-x-1 text-[12px] text-secondary">
            {[project.category || "商品待填写", goalLabel(project.campaign_goal), project.status === "done" ? fmtSec(project.duration) : "双平台"].map((label, index) => <span key={index}>{index > 0 && " | "}{label}</span>)}
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-x-1.5 border-t border-border-warm pt-2.5 text-[12.5px] text-muted">
            {project.status === "running" ? <><span className="size-2 rounded-full bg-warning" /><b className="text-warning">拍摄中</b><span>{project.progress}% · {STEPS[project.step - 1]}</span></> :
              project.status === "done" ? <><CheckCircle2 className="size-3.5 text-success" /><b className="text-success">已完成</b><span>{aspectLabel(project.aspect_ratio)}</span></> :
                <><b className="text-secondary">待继续</b><span>停在第 {project.step} 步 · {STEPS[project.step - 1]}</span></>}
          </div>
          {project.status === "running" && <progress aria-label="拍摄进度" className="work-progress mt-2 h-1 w-full" max={100} value={project.progress} />}
        </div>
        <span className="hidden size-8 shrink-0 place-items-center rounded-full bg-accent-soft text-coffee sm:grid"><ArrowRight className="size-4" /></span>
      </Link>
      {actions && <div className="flex flex-wrap items-center justify-end gap-1 border-t border-border-warm px-2.5 py-2">{actions}</div>}
    </article>
  );
}
