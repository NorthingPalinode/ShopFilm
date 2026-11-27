"""Preview / export rendering. Both use the same timeline, the same overlay PNGs and the same audio mix."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import STORAGE_DIR
from .bootstrap_assets import bgm_path
from .media import probe, run_ffmpeg, short_hash

MIN_TOTAL, MAX_TOTAL = 15.0, 30.0
TTS_OFFSET = 0.3
TTS_TAIL = 0.15
MAX_TEMPO = 1.15
BGM_GAIN = 0.13  # ≈ -18 dB


@dataclass
class Segment:
    shot_id: str
    duration: float
    source: Path | None          # video clip or keyframe still
    source_key: str              # asset id used for caching
    is_still: bool
    overlay: Path | None
    tts: Path | None
    tts_duration: float = 0.0
    is_mock: bool = False


@dataclass
class RenderResult:
    path: Path
    duration: float
    warnings: list[str] = field(default_factory=list)
    is_mock: bool = False


def _norm_segment(seg: Segment, w: int, h: int, crf: int, burn_overlay: bool) -> Path:
    ov_key = seg.overlay.name if (burn_overlay and seg.overlay) else "none"
    out = STORAGE_DIR / "cache" / f"seg_{short_hash(seg.source_key, seg.duration, w, h, crf, ov_key)}.mp4"
    if out.exists():
        return out
    base = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30"
    args: list[str] = []
    if seg.source is None:
        args += ["-f", "lavfi", "-i", f"color=c=0xEFE7DD:s={w}x{h}:r=30"]
    elif seg.is_still:
        args += ["-loop", "1", "-framerate", "30", "-i", str(seg.source)]
    else:
        args += ["-i", str(seg.source)]
        base += f",tpad=stop_mode=clone:stop_duration={seg.duration + 1}"
    if burn_overlay and seg.overlay:
        args += ["-loop", "1", "-i", str(seg.overlay)]
        fc = f"[0:v]{base}[v];[1:v]scale={w}:{h}[o];[v][o]overlay=0:0:shortest=0,format=yuv420p[out]"
    else:
        fc = f"[0:v]{base},format=yuv420p[out]"
    tmp = out.with_suffix(".part.mp4")
    run_ffmpeg([
        *args, "-filter_complex", fc, "-map", "[out]", "-t", f"{seg.duration:.3f}", "-r", "30", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-video_track_timescale", "15360", str(tmp),
    ])
    tmp.replace(out)
    return out


def render(segments: list[Segment], bgm_id: str, kind: str, out_path: Path) -> RenderResult:
    if not segments:
        raise ValueError("没有可渲染的镜头")
    w, h, crf = (540, 960, 27) if kind == "preview" else (1080, 1920, 19)
    burn = kind == "export"
    total = sum(s.duration for s in segments)
    warnings: list[str] = []
    if kind == "export" and not (MIN_TOTAL <= total <= MAX_TOTAL):
        raise ValueError(f"总时长 {total:.1f}s 不在 15–30 秒范围内")

    # 1) normalized segments -> concat (stream copy)
    parts = [_norm_segment(s, w, h, crf, burn) for s in segments]
    work = STORAGE_DIR / "cache" / f"work_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    concat_list = work / "list.txt"
    concat_list.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    video_only = work / "video.mp4"
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(video_only)])

    # 2) audio: BGM bed + per-shot narration at shot start + offset
    inputs = ["-i", str(video_only), "-stream_loop", "-1", "-i", str(bgm_path(bgm_id))]
    filters = [
        f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{total:.3f},asetpts=N/SR/TB,"
        f"volume={BGM_GAIN},afade=t=in:st=0:d=0.8,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5[bgm]"
    ]
    mix = ["[bgm]"]
    t = 0.0
    idx = 2
    for i, s in enumerate(segments):
        if s.tts and s.tts.exists():
            avail = s.duration - TTS_OFFSET - TTS_TAIL
            tempo = 1.0
            if s.tts_duration > avail > 0:
                tempo = s.tts_duration / avail
                if tempo > MAX_TEMPO:
                    warnings.append(f"镜头 {i + 1} 口播偏长（需 {tempo:.2f} 倍速），已限制为 {MAX_TEMPO} 倍，建议缩短文案")
                    tempo = MAX_TEMPO
            delay = int((t + TTS_OFFSET) * 1000)
            inputs += ["-i", str(s.tts)]
            chain = f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo"
            if tempo > 1.001:
                chain += f",atempo={tempo:.3f}"
            chain += f",adelay={delay}|{delay},volume=1.6[t{idx}]"
            filters.append(chain)
            mix.append(f"[t{idx}]")
            idx += 1
        t += s.duration
    filters.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.95[a]")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".part.mp4")
    run_ffmpeg([
        *inputs, "-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(tmp),
    ])
    tmp.replace(out_path)
    for p in work.iterdir():
        p.unlink(missing_ok=True)
    work.rmdir()

    actual = probe(out_path).get("duration", total)
    if kind == "export" and not (MIN_TOTAL - 0.2 <= actual <= MAX_TOTAL + 0.2):
        warnings.append(f"实际导出时长 {actual:.2f}s 与预期不符")
    return RenderResult(out_path, actual, warnings, any(s.is_mock for s in segments))
