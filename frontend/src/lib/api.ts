import type {
  ArchiveSummary,
  Bgm,
  ChecklistItem,
  Job,
  ModelRegistryState,
  ModelSlot,
  ProjectState,
  ProjectSummary,
  ProviderInfo,
  Task,
} from "./types";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const isForm = body instanceof FormData;
  const res = await fetch(url, {
    method,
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
  setActiveModel: (slot: ModelSlot, profile_id: string) =>
    req<{ registry: ModelRegistryState; providers: Record<string, ProviderInfo> }>("PUT", "/api/system/models/active", {
      slot,
      profile_id,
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
  archive: () => req<ArchiveSummary>("GET", "/api/system/archive"),
  bgm: () => req<Bgm[]>("GET", "/api/bgm"),

  listProjects: () => req<ProjectSummary[]>("GET", "/api/projects"),
  createProject: () => req<{ id: string }>("POST", "/api/projects", {}),
  createDemo: () => req<{ id: string }>("POST", "/api/projects/demo"),
  getProject: (id: string) => req<ProjectState>("GET", P(id)),
  patchProject: (id: string, body: Partial<{ title: string; platform: string; campaign_goal: string; bgm_id: string }>) =>
    req<ProjectState>("PATCH", P(id), body),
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

  genConcepts: (id: string, refine = "") => req<ProjectState>("POST", `${P(id)}/concepts/generate`, { refine }),
  selectConcept: (id: string, cid: string) => req<ProjectState>("POST", `${P(id)}/concepts/${cid}/select`),
  genStoryboard: (id: string) => req<ProjectState>("POST", `${P(id)}/storyboard/generate`),

  patchShot: (sid: string, body: Record<string, unknown>) => req<{ ok: boolean; overlay_url: string }>("PATCH", `/api/shots/${sid}`, body),
  genKeyframes: (id: string, onlyMissing = true) =>
    req<ProjectState>("POST", `${P(id)}/keyframes/generate-all?only_missing=${onlyMissing}`),
  regenKeyframe: (sid: string) => req<{ task_id: string }>("POST", `/api/shots/${sid}/keyframe/regenerate`),
  approveKeyframe: (sid: string, approved = true) => req<{ ok: boolean }>("POST", `/api/shots/${sid}/keyframe/approve?approved=${approved}`),

  genVideos: (id: string) => req<ProjectState>("POST", `${P(id)}/videos/generate-all`),
  genVideo: (sid: string) => req<{ task_id: string }>("POST", `/api/shots/${sid}/video/generate`),
  regenVideo: (sid: string, feedback: string, chips: string[]) =>
    req<{ task_id: string }>("POST", `/api/shots/${sid}/video/regenerate`, { feedback, chips }),
  selectVideo: (sid: string, task_id: string) => req<{ ok: boolean }>("POST", `/api/shots/${sid}/video/select`, { task_id }),
  task: (tid: string) => req<Task>("GET", `/api/tasks/${tid}`),

  preview: (id: string) => req<{ job_id: string }>("POST", `${P(id)}/preview`),
  checklist: (id: string) => req<{ total_duration: number; items: ChecklistItem[] }>("GET", `${P(id)}/checklist`),
  export: (id: string, confirmations: Record<string, boolean>) =>
    req<{ job_id: string }>("POST", `${P(id)}/export`, { confirmations }),
  getExport: (jid: string) => req<Job>("GET", `/api/exports/${jid}`),
  downloadUrl: (jid: string) => `/api/exports/${jid}/download`,
};
