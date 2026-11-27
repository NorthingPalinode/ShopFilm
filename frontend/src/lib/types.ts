export type FieldSource = "user_text" | "image" | "inferred" | "missing" | "user_edit";
export type TaskStatus = "pending" | "running" | "succeeded" | "failed";

export interface Brief {
  raw_prompt: string;
  shop_name: string;
  name: string;
  category: string;
  price_text: string;
  promo_text: string;
  selling_points: string[];
  ingredients: string[];
  visual_features: string;
  field_sources: Partial<Record<string, FieldSource>>;
  is_locked: boolean;
  version: number;
}

export interface StyleBible {
  palette: string[];
  lighting: string;
  camera: string;
  mood: string;
  pace: string;
  positive: string;
  negative: string;
}

export interface Concept {
  id: string;
  round_no: number;
  title: string;
  tag: string;
  is_recommended: boolean;
  theme: string;
  hook: string;
  script_summary: string;
  duration_sec: number;
  style_bible: StyleBible;
  audio_tone: string;
  director_rationale: string;
  refine_instruction: string;
  cover_url: string | null;
  stale: boolean;
}

export interface Task {
  id: string;
  kind: "keyframe" | "video";
  version_no: number;
  status: TaskStatus;
  provider: string;
  model_name: string;
  error: string;
  feedback: string;
  change_summary: string;
  prompt_used: string;
  url: string | null;
  is_mock: boolean | null;
  input_keyframe_asset_id: string | null;
  elapsed_sec: number | null;
  created_at: string | null;
}

export interface Shot {
  id: string;
  order_index: number;
  shot_type: "process" | "hero" | "outro";
  title: string;
  duration_sec: number;
  camera_scale: string;
  camera_movement: string;
  visual_description_zh: string;
  director_intent_zh: string;
  photo_elements_zh: string;
  ai_elements_zh: string;
  narration_text: string;
  subtitle_text: string;
  overlay_badge_text: string;
  keyframe_prompt: string;
  video_prompt: string;
  char_limit: number;
  ref_url: string | null;
  keyframe_url: string | null;
  keyframe_is_mock: boolean | null;
  keyframe_approved: boolean;
  keyframe_task: Task | null;
  keyframe_stale: boolean;
  video_versions: Task[];
  active_video_task_id: string | null;
  video_stale: boolean;
  tts_stale: boolean;
  overlay_url: string;
  start: number;
  end: number;
}

export interface Job {
  id: string;
  status: "pending" | "rendering" | "succeeded" | "failed";
  url: string | null;
  duration_sec: number | null;
  warnings: string[];
  error: string;
  signature?: string;
  created_at?: string | null;
}

export interface ProviderInfo {
  provider: string;
  model: string;
  is_mock: boolean;
  profile_id?: string;
}

export type ModelSlot = "llm" | "image" | "video" | "tts";

export interface ModelProfile {
  id: string;
  slot: ModelSlot;
  label: string;
  provider_type: string;
  provider_label: string;
  model: string;
  vlm_model: string;
  base_url: string;
  env_key_name: string;
  voice: string;
  voice_reference_audio: string;
  extra: Record<string, unknown>;
  is_preset: boolean;
  is_mock: boolean;
  description: string;
  has_api_key: boolean;
  api_key_masked: string;
  key_source: "custom" | "env" | "missing";
}

export interface ModelRegistryState {
  active: Record<ModelSlot, string>;
  slots: Record<ModelSlot, ModelProfile[]>;
}

export interface ArchiveSummary {
  archive_dir: string;
  total_files: number;
  total_bytes: number;
  categories: Record<string, { count: number; bytes: number }>;
}

export interface Autopilot {
  running: boolean;
  step: number;
  message: string;
  error: string | null;
}

export interface ProjectState {
  project: {
    id: string;
    title: string;
    stage: string;
    platform: "xiaohongshu" | "douyin";
    campaign_goal: string;
    bgm_id: string;
    is_demo: boolean;
    selected_concept_id: string | null;
    autopilot: Autopilot | null;
    updated_at: string | null;
  };
  brief: Brief;
  images: { id: string; url: string }[];
  concepts: Concept[];
  style_bible: StyleBible | null;
  shots: Shot[];
  total_duration: number;
  preview: Job | null;
  preview_stale: boolean;
  export: Job | null;
  stats: {
    video_generations: number;
    keyframe_generations: number;
    failed: number;
    generation_seconds: number;
    running: number;
  };
  providers: Record<"llm" | "vlm" | "image" | "video" | "tts", ProviderInfo>;
}

export interface ProjectSummary {
  id: string;
  title: string;
  stage: string;
  is_demo: boolean;
  updated_at: string | null;
  thumb: string | null;
}

export interface ChecklistItem {
  key: string;
  label: string;
  ok: boolean;
  detail: string;
  blocking: boolean;
  manual: boolean;
}

export interface Bgm {
  id: string;
  title: string;
  author: string;
  license: string;
  url: string;
}
