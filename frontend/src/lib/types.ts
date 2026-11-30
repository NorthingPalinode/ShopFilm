export type FieldSource = "user_text" | "user_form" | "image" | "inferred" | "missing" | "user_edit";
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
  error_code?: string | null;
  request_id?: string | null;
  feedback: string;
  change_summary: string;
  prompt_used: string;
  url: string | null;
  is_mock: boolean | null;
  input_keyframe_asset_id: string | null;
  elapsed_sec: number | null;
  candidates?: { asset_id: string; url: string | null }[];
  critic?: Critic | null;
  qc?: VideoQC | null;
  qc_status?: "running" | "done" | "skipped" | null;
  created_at: string | null;
}

export interface VideoQC {
  passed: boolean;
  total: number;
  scores: { product: number; artifacts: number; action: number };
  motion: number;
  static: boolean;
  summary: string;
  issues: string[];
  fix: string;
  has_ref: boolean;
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
  voice_timed: boolean;
  ref_url: string | null;
  ref_mode: "product" | "none";
  tts_url: string | null;
  tts_duration: number | null;
  primary_action: string;
  end_state: string;
  transition_in: string;
  keywords: string[];
  recipe: string;
  recipe_name: string;
  keyframe_url: string | null;
  keyframe_is_mock: boolean | null;
  keyframe_approved: boolean;
  keyframe_task: Task | null;
  keyframe_stale: boolean;
  video_versions: Task[];
  active_video_task_id: string | null;
  video_stale: boolean;
  video_too_short: boolean;
  tts_stale: boolean;
  overlay_url: string;
  start: number;
  end: number;
}

export type AspectRatio = "9:16" | "16:9";

export interface Job {
  id: string;
  status: "pending" | "rendering" | "succeeded" | "failed";
  url: string | null;
  duration_sec: number | null;
  aspect_ratio?: AspectRatio;
  warnings: string[];
  error: string;
  signature?: string;
  created_at?: string | null;
}

export interface FinishedPreview {
  preview: Job;
  includes_end_card: boolean | null;
  shots: { id: string; duration: number; video_task: string | null }[];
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
  display_name?: string;
  video_options?: { resolution: string; seconds: [number, number]; description: string }[];
}

export interface ProductionEstimate {
  min_seconds: number;
  max_seconds: number;
  shot_min_seconds: number;
  shot_max_seconds: number;
  model: string;
  duration: number;
  duration_options: Record<number, number>;
}

export interface ProductionStatus extends ProductionEstimate {
  status: "running" | "done" | "draft";
  step: number;
  progress: number;
  remaining_seconds: number;
}

export interface ProjectSettings {
  aspect_ratio: AspectRatio;
  campaign_goal: string;
  target_shot_count: number;
  video_profile_id: string | null;
  video_resolution: string | null;
  video_last_frame?: boolean | null;
  use_native_audio: boolean;
  sound_only: boolean;
  voice_key: string | null;
  voice_style?: string | null;
  speech_rate?: number | null;
  template_id: string | null;
  bgm_id?: string;
}

export interface ShotRecipeItem {
  id: string;
  name: string;
  pack: string;
  pack_label: string;
  packs?: string[];
  roles: string[];
  ref_mode: "product" | "none";
  scale: string;
  camera: string;
  action: string;
  job: string;
  risk: string;
  hook: boolean;
}

export interface FilmTemplate {
  id: string;
  title: string;
  category: string;
  goal: string;
  description: string;
  shot_count: number;
  duration: number;
  shots: { id: string; name: string }[];
  style_bible: StyleBible;
  bgm_id: string;
  subtitle_style: string;
  subtitle_name: string;
  voice_key: string | null;
  cover_url: string | null;
  covers?: Partial<Record<AspectRatio, string>>;
  aspect_ratio?: AspectRatio;
  mine: boolean;
}

export interface ShopProfile {
  name: string;
  branch: string;
  address: string;
  hours: string;
  tagline: string;
  brand_color: string;
  auto_end_card: boolean;
  logo_url: string | null;
  qr_url: string | null;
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
  project: ProjectSettings & {
    id: string;
    title: string;
    stage: string;
    aspect_ratio_locked: boolean;
    platform: "xiaohongshu" | "douyin";
    campaign_goal: string;
    bgm_id: string;
    is_demo: boolean;
    selected_concept_id: string | null;
    target_shot_count: number;
    autopilot: Autopilot | null;
    journal: JournalEntry[];
    publish_pack: PublishPack | DualPublishPack | null;
    publish_stale: boolean;
    publish_cover_outdated?: boolean;
    subtitle_style: string;
    updated_at: string | null;
    production: ProductionStatus;
  };
  brief: Brief;
  images: { id: string; url: string }[];
  concepts: Concept[];
  style_bible: StyleBible | null;
  edit_chips: string[];
  shots: Shot[];
  total_duration: number;
  narration_target: number;
  end_card_seconds: number;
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

export interface ProjectSummary extends ProductionStatus {
  id: string;
  title: string;
  stage: string;
  is_demo: boolean;
  updated_at: string | null;
  thumb: string | null;
  category: string;
  campaign_goal: string;
  aspect_ratio: AspectRatio;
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
  mood?: string;
  tags?: string[];
  author: string;
  license: string;
  source_url?: string;
  url: string;
}

export interface VoiceOption {
  key: string;
  profile_id: string;
  voice: string;
  name: string;
  gender: "female" | "male";
  desc: string;
  tags?: string[];
  available: boolean;
  supports_style: boolean;
}

export interface VoiceState {
  voices: VoiceOption[];
  current: { key: string | null; profile_id: string; label: string; style: string; speech_rate: number };
  style_presets: { label: string; text: string }[];
}

export interface CriticScore {
  index: number;
  product_fidelity: number;
  text_artifacts: number;
  intent_match: number;
  issues: string[];
  total: number;
}

export interface Critic {
  best: number;
  scores: CriticScore[];
  summary: string;
  fix: string;
  passed: boolean;
  has_ref: boolean;
}

export interface JournalEntry {
  t: string | null;
  step: number;
  kind: string;
  text: string;
  image: string | null;
}

export interface PublishPack {
  titles: string[];
  body: string;
  hashtags: string[];
  issues: string[];
  cover_url: string | null;
  landscape_cover_url?: string | null;
}

export interface DualPublishPack {
  douyin: PublishPack;
  xiaohongshu: PublishPack;
  signature: string;
  cover_art_fallback?: boolean;
}
