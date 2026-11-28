import type { ProjectSummary } from "./types";

export const GOALS = [
  ["new_launch", "新品上市"],
  ["promotion", "限时促销"],
  ["seasonal", "节日活动"],
  ["visit", "探店打卡"],
  ["opening", "开业宣传"],
] as const;

export const goalLabel = (value: string) => GOALS.find(([key]) => key === value)?.[1] ?? value;
export const STEPS = ["商品与需求", "创意方案", "分镜与首帧", "生成视频", "预览导出"];
export const projectUrl = (project: ProjectSummary) =>
  project.status === "draft" ? `/p/${project.id}?step=${project.step}` : `/film/${project.id}`;

export function timeRange(min: number, max: number) {
  if (max < 60) return `${min === max ? min : `${min}–${max}`} 秒`;
  const lower = Math.max(1, Math.floor(min / 60));
  const upper = Math.max(lower, Math.ceil(max / 60));
  return `${lower === upper ? lower : `${lower}–${upper}`} 分钟`;
}
