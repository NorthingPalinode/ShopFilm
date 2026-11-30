import type { AspectRatio, FilmTemplate, ProjectSummary, Shot } from "./types";

export const DEFAULT_ASPECT_RATIO: AspectRatio = "9:16";
export const ASPECT_RATIOS = [DEFAULT_ASPECT_RATIO, "16:9"] as const;
export const aspectLabel = (ratio: AspectRatio = DEFAULT_ASPECT_RATIO) =>
  ratio === "16:9" ? "横屏 16:9" : "竖屏 9:16";
export const aspectCss = (ratio: AspectRatio = DEFAULT_ASPECT_RATIO) => ratio.replace(":", " / ");
export const templateCover = (template: FilmTemplate, ratio: AspectRatio) => template.covers?.[ratio] ?? template.cover_url;
export const templateCreateUrl = (template: FilmTemplate, ratio: AspectRatio) =>
  `/create?${new URLSearchParams({ template: template.id, ratio })}`;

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

export function filmDuration(seconds: number, includesEndCard: boolean | null, ratio?: AspectRatio) {
  const card = includesEndCard === null ? "" : includesEndCard ? " · 含门店卡" : " · 不含门店卡";
  return `约 ${Math.round(seconds)} 秒 · ${aspectLabel(ratio)}${card}`;
}

export function shotDescription(shot: Shot) {
  const intent = shot.director_intent_zh.trim();
  if (intent && !intent.startsWith("沿用模板的")) return intent;
  const recipeNotes: Record<string, string> = {
    macro_push: "从近处拍，让顾客看清商品的质感。",
    light_sweep: "让光线扫过商品，突出颜色和层次。",
    hand_pickup: "拿起商品展示，让顾客看到它拿在手里的样子。",
    still_outro: "最后停留一会儿，让顾客看清卖点和活动。",
  };
  return recipeNotes[shot.recipe] ?? {
    process: "用细节吸引顾客继续看。",
    hero: "让顾客看清商品的样子和特色。",
    outro: "带顾客回顾这条短片的主要卖点。",
  }[shot.shot_type];
}
