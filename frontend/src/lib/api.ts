import type {
  ArchiveSummary,
  Bgm,
  Brief,
  ChecklistItem,
  Job,
  ModelRegistryState,
  ModelSlot,
  ProjectState,
  ProjectSettings,
  ProjectSummary,
  ProductionEstimate,
  FilmTemplate,
  FinishedPreview,
  ShotRecipeItem,
  ShopProfile,
  ProviderInfo,
  VoiceState,
  Task,
} from "./types";

type ProductDetails = Pick<Brief, "name" | "category" | "price_text" | "promo_text" | "shop_name" | "selling_points" | "ingredients" | "visual_features">;

async function req<T>(method: string, url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const isForm = body instanceof FormData;
  const res = await fetch(url, {
    method,
    signal,
    headers: body === undefined || isForm ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* keep statusText */
    }
    throw new Error(msg || `请求失败 (${res.status})`);
  }
  return res.json() as Promise<T>;
}

const P = (id: string) => `/api/projects/${id}`;

export const api = {
  providers: () => req<Record<string, ProviderInfo>>("GET", "/api/system/providers"),
  models: () => req<ModelRegistryState>("GET", "/api/system/models"),
  estimate: (shot_count: number, video_profile_id?: string, video_resolution?: string) => {
    const query = new URLSearchParams({ shot_count: String(shot_count) });
    if (video_profile_id) query.set("video_profile_id", video_profile_id);
    if (video_resolution) query.set("video_resolution", video_resolution);
    return req<ProductionEstimate>("GET", `/api/system/estimate?${query}`);
  },
  templates: () => req<FilmTemplate[]>("GET", "/api/templates"),
  recipes: () => req<ShotRecipeItem[]>("GET", "/api/recipes"),
  shop: () => req<ShopProfile>("GET", "/api/shop"),
  saveShop: (profile: Omit<ShopProfile, "logo_url" | "qr_url">) => req<ShopProfile>("PUT", "/api/shop", profile),
  uploadShop: (kind: "logo" | "qr", file: File) => {
    const form = new FormData();
    form.append("file", file);
    return req<ShopProfile>("POST", `/api/shop/assets/${kind}`, form);
  },
  setActiveModel: (slot: ModelSlot, profile_id: string) =>
    req<{ registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>("PUT", "/api/system/models/active", {
      slot,
      profile_id,
    }),
  updateModelOptions: (slot: ModelSlot, extra: Record<string, unknown>, profile_id?: string) =>
    req<{ registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>("PUT", "/api/system/models/options", {
      slot,
      profile_id,
      extra,
    }),
  upsertCustomModel: (body: Record<string, unknown>) =>
    req<{ registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>("POST", "/api/system/models/custom", body),
  importModels: (models: Record<string, unknown>[]) =>
    req<{ imported_count: number; registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>(
      "POST",
      "/api/system/models/import",
      { models },
    ),
  deleteCustomModel: (pid: string) =>
    req<{ registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>("DELETE", `/api/system/models/custom/${pid}`),
  testModel: (pid: string) => req<{ ok: boolean; message: string }>("POST", `/api/system/models/${pid}/test`),
  voices: () => req<VoiceState>("GET", "/api/system/voices"),
  setVoice: (body: { key?: string | null; style?: string; speech_rate?: number }) =>
    req<VoiceState & { providers: Record<string, ProviderInfo> }>("PUT", "/api/system/voices", body),
  previewVoice: (body: { key: string; style?: string; speech_rate?: number; text?: string }) =>
    req<{ url: string }>("POST", "/api/system/voices/preview", body),
  archive: () => req<ArchiveSummary>("GET", "/api/system/archive"),
  bgm: () => req<Bgm[]>("GET", "/api/bgm"),

  listProjects: () => req<ProjectSummary[]>("GET", "/api/projects"),
  createProject: (settings: Partial<ProjectSettings> & {
    title?: string;
    raw_prompt?: string;
    product_name?: string;
    category?: string;
    price_text?: string;
    promo_text?: string;
    selling_points?: string[];
  } = {}) =>
    req<{ id: string }>("POST", "/api/projects", settings),
  createDemo: () => req<{ id: string }>("POST", "/api/projects/demo"),
  getProject: (id: string) => req<ProjectState>("GET", P(id)),
  patchProject: (id: string, body: Partial<ProjectSettings & { title: string }>) =>
    req<ProjectState>("PATCH", P(id), body),
  reuseProject: (id: string) => req<{ id: string }>("POST", `${P(id)}/reuse`),
  deleteProject: (id: string) => req<{ ok: boolean }>("DELETE", P(id)),
  autopilot: (id: string) => req<{ ok: boolean }>("POST", `${P(id)}/autopilot`),

  upload: (id: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return req<ProjectState>("POST", `${P(id)}/assets`, fd);
  },
  deleteImage: (id: string, aid: string) => req<ProjectState>("DELETE", `${P(id)}/assets/${aid}`),
  analyze: (id: string, raw_prompt?: string) => req<ProjectState>("POST", `${P(id)}/analyze`, { raw_prompt }),
  putBrief: (id: string, body: Record<string, unknown>) => req<ProjectState>("PUT", `${P(id)}/product-brief`, body),
  analyzeQuick: (files: File[], rawPrompt: string, signal: AbortSignal) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    form.append("raw_prompt", rawPrompt);
    return req<ProductDetails>("POST", "/api/quick/analyze", form, signal);
  },
  putQuickBrief: (id: string, body: Partial<ProductDetails> & { raw_prompt: string; lock: boolean }) =>
    req<{ ok: boolean }>("PUT", `/api/quick/projects/${id}/product-brief`, body),

  genConcepts: (id: string, refine = "") => req<ProjectState>("POST", `${P(id)}/concepts/generate`, { refine }),
  selectConcept: (id: string, cid: string) => req<ProjectState>("POST", `${P(id)}/concepts/${cid}/select`),
  genStoryboard: (id: string, shot_count?: number) =>
    req<ProjectState>("POST", `${P(id)}/storyboard/generate`, shot_count ? { shot_count } : {}),
  addShot: (id: string, body?: { after_shot_id?: string; shot_type?: string }) =>
    req<ProjectState>("POST", `${P(id)}/shots`, body ?? {}),
  deleteShot: (sid: string) => req<ProjectState>("DELETE", `/api/shots/${sid}`),

  patchShot: (sid: string, body: Record<string, unknown>) => req<{ ok: boolean; overlay_url: string }>("PATCH", `/api/shots/${sid}`, body),
  genKeyframes: (id: string, onlyMissing = true) =>
    req<ProjectState>("POST", `${P(id)}/keyframes/generate-all?only_missing=${onlyMissing}`),
  regenKeyframe: (sid: string, feedback = "", chips: string[] = [], compositionOnly = false) =>
    req<{ task_id: string }>("POST", `/api/shots/${sid}/keyframe/regenerate`, { feedback, chips, composition_only: compositionOnly }),
  prepareVoice: (id: string, expand = false) =>
    req<ProjectState & { voice: { expanded: number[]; retake: number[]; total_duration: number } }>("POST", `${P(id)}/voice/prepare?expand=${expand}`),
  chooseKeyframe: (sid: string, asset_id: string) => req<{ ok: boolean }>("POST", `/api/shots/${sid}/keyframe/choose`, { asset_id }),
  approveKeyframe: (sid: string, approved = true) => req<{ ok: boolean }>("POST", `/api/shots/${sid}/keyframe/approve?approved=${approved}`),

  genVideos: (id: string) => req<ProjectState>("POST", `${P(id)}/videos/generate-all`),
  genVideo: (sid: string) => req<{ task_id: string }>("POST", `/api/shots/${sid}/video/generate`),
  regenVideo: (sid: string, feedback: string, chips: string[]) =>
    req<{ task_id: string }>("POST", `/api/shots/${sid}/video/regenerate`, { feedback, chips }),
  selectVideo: (sid: string, task_id: string) => req<{ ok: boolean }>("POST", `/api/shots/${sid}/video/select`, { task_id }),
  task: (tid: string) => req<Task>("GET", `/api/tasks/${tid}`),

  preview: (id: string) => req<{ job_id: string }>("POST", `${P(id)}/preview`),
  finishedPreview: (id: string) => req<FinishedPreview | null>("GET", `${P(id)}/finished-preview`),
  publishPack: (id: string) => req<ProjectState>("POST", `${P(id)}/publish-pack`),
  shareFilm: (id: string) => req<{ url: string }>("POST", `${P(id)}/share`),
  saveTemplate: (id: string) => req<FilmTemplate>("POST", `${P(id)}/template`),
  checklist: (id: string) => req<{ total_duration: number; items: ChecklistItem[] }>("GET", `${P(id)}/checklist`),
  export: (id: string, confirmations: Record<string, boolean>) =>
    req<{ job_id: string }>("POST", `${P(id)}/export`, { confirmations }),
  getExport: (jid: string) => req<Job>("GET", `/api/exports/${jid}`),
  downloadUrl: (jid: string) => `/api/exports/${jid}/download`,
};
