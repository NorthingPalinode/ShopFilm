import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import MAX_SHOT_SECONDS, MIN_SHOT_SECONDS
from .db import Base
from .framing import AspectRatio, PORTRAIT


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    """SQLite drops tzinfo; all stored datetimes are UTC."""
    if not dt:
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    guest_session: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    title: Mapped[str] = mapped_column(String, default="未命名项目")
    # input | concept | storyboard | generating | editing | exported
    stage: Mapped[str] = mapped_column(String, default="input")
    platform: Mapped[str] = mapped_column(String, default="xiaohongshu")
    campaign_goal: Mapped[str] = mapped_column(String, default="new_launch")
    aspect_ratio: Mapped[AspectRatio] = mapped_column(String, default=PORTRAIT)
    selected_concept_id: Mapped[str | None] = mapped_column(String, nullable=True)
    target_shot_count: Mapped[int] = mapped_column(Integer, default=4)
    video_profile_id: Mapped[str | None] = mapped_column(String, nullable=True)
    video_resolution: Mapped[str | None] = mapped_column(String, nullable=True)
    video_last_frame: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    use_native_audio: Mapped[bool] = mapped_column(Boolean, default=True)
    sound_only: Mapped[bool] = mapped_column(Boolean, default=False)
    voice_key: Mapped[str | None] = mapped_column(String, nullable=True)
    voice_style: Mapped[str | None] = mapped_column(Text, nullable=True)
    speech_rate: Mapped[int | None] = mapped_column(Integer, nullable=True)
    template_id: Mapped[str | None] = mapped_column(String, nullable=True)
    style_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    subtitle_style: Mapped[str] = mapped_column(String, default="classic")
    share_token: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    bgm_id: Mapped[str] = mapped_column(String, default="warm_cafe")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    autopilot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    journal: Mapped[list] = mapped_column(JSON, default=list)  # director's notes, see services/journal.py
    publish_pack: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    brief: Mapped["ProductBrief | None"] = relationship(back_populates="project", uselist=False, cascade="all, delete-orphan")


class ProductBrief(Base):
    __tablename__ = "product_briefs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    raw_prompt: Mapped[str] = mapped_column(Text, default="")
    shop_name: Mapped[str] = mapped_column(String, default="")
    name: Mapped[str] = mapped_column(String, default="")
    category: Mapped[str] = mapped_column(String, default="")
    price_text: Mapped[str] = mapped_column(String, default="")
    promo_text: Mapped[str] = mapped_column(String, default="")
    selling_points: Mapped[list] = mapped_column(JSON, default=list)
    ingredients: Mapped[list] = mapped_column(JSON, default=list)
    visual_features: Mapped[str] = mapped_column(Text, default="")
    field_sources: Mapped[dict] = mapped_column(JSON, default=dict)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=0)

    project: Mapped[Project] = relationship(back_populates="brief")


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # product_image | keyframe | video_clip | tts_audio | preview_mp4 | export_mp4 | cover
    asset_type: Mapped[str] = mapped_column(String)
    local_path: Mapped[str] = mapped_column(String)  # relative to STORAGE_DIR, posix
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_provider: Mapped[str] = mapped_column(String, default="")
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CreativeBrief(Base):
    __tablename__ = "creative_briefs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    round_no: Mapped[int] = mapped_column(Integer, default=1)
    brief_version: Mapped[int] = mapped_column(Integer, default=0)
    refine_instruction: Mapped[str] = mapped_column(String, default="")
    title: Mapped[str] = mapped_column(String)
    tag: Mapped[str] = mapped_column(String, default="")
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)
    theme: Mapped[str] = mapped_column(Text, default="")
    hook: Mapped[str] = mapped_column(Text, default="")
    script_summary: Mapped[str] = mapped_column(Text, default="")
    duration_sec: Mapped[int] = mapped_column(Integer, default=20)
    style_bible: Mapped[dict] = mapped_column(JSON, default=dict)
    audio_tone: Mapped[str] = mapped_column(String, default="")
    director_rationale: Mapped[str] = mapped_column(Text, default="")
    cover_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Shot(Base):
    __tablename__ = "shots"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    concept_id: Mapped[str] = mapped_column(ForeignKey("creative_briefs.id", ondelete="CASCADE"), index=True)
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    shot_type: Mapped[str] = mapped_column(String, default="process")  # process | hero | outro
    title: Mapped[str] = mapped_column(String, default="")
    duration_sec: Mapped[int] = mapped_column(Integer, default=5)
    voice_duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    camera_scale: Mapped[str] = mapped_column(String, default="")
    camera_movement: Mapped[str] = mapped_column(String, default="")
    visual_description_zh: Mapped[str] = mapped_column(Text, default="")
    director_intent_zh: Mapped[str] = mapped_column(Text, default="")
    photo_elements_zh: Mapped[str] = mapped_column(Text, default="")  # 来自你的照片
    ai_elements_zh: Mapped[str] = mapped_column(Text, default="")     # AI 补充场景
    narration_text: Mapped[str] = mapped_column(Text, default="")
    subtitle_text: Mapped[str] = mapped_column(Text, default="")
    overlay_badge_text: Mapped[str] = mapped_column(String, default="")
    keyframe_prompt: Mapped[str] = mapped_column(Text, default="")
    video_prompt: Mapped[str] = mapped_column(Text, default="")
    ref_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    keyframe_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    keyframe_source_hash: Mapped[str] = mapped_column(String, default="")
    keyframe_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    active_video_task_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tts_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    tts_text: Mapped[str] = mapped_column(Text, default="")
    tts_words: Mapped[list] = mapped_column(JSON, default=list)  # [[text, start, end]] relative to clip
    transition_in: Mapped[str] = mapped_column(String, default="")  # xfade name into this shot ("" = auto)
    recipe: Mapped[str] = mapped_column(String, default="")  # shot recipe id (services/shot_recipes.py)
    keywords: Mapped[list] = mapped_column(JSON, default=list)       # subtitle words to highlight
    ref_mode: Mapped[str] = mapped_column(String, default="product")  # product | none
    primary_action: Mapped[str] = mapped_column(Text, default="")
    end_state: Mapped[str] = mapped_column(Text, default="")

    @property
    def timeline_duration(self) -> float:
        if self.voice_duration_sec is not None:
            return max(MIN_SHOT_SECONDS, self.voice_duration_sec)
        return min(MAX_SHOT_SECONDS, max(MIN_SHOT_SECONDS, self.duration_sec))


class GenerationTask(Base):
    __tablename__ = "generation_tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    shot_id: Mapped[str] = mapped_column(ForeignKey("shots.id", ondelete="CASCADE"), index=True)
    task_kind: Mapped[str] = mapped_column(String)  # keyframe | video
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    provider: Mapped[str] = mapped_column(String, default="")
    model_name: Mapped[str] = mapped_column(String, default="")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    external_task_id: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | running | succeeded | failed
    user_feedback_zh: Mapped[str] = mapped_column(Text, default="")
    change_summary_zh: Mapped[str] = mapped_column(Text, default="")
    prompt_used: Mapped[str] = mapped_column(Text, default="")
    input_keyframe_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    input_ref_asset_ids: Mapped[list] = mapped_column(JSON, default=list)
    result_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExportJob(Base):
    __tablename__ = "export_jobs"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String, default="export")  # preview | export
    status: Mapped[str] = mapped_column(String, default="pending")  # pending | rendering | succeeded | failed
    config_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(String, default="")
    output_asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
