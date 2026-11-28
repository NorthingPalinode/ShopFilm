"""Preview / export rendering. Both use the same timeline, layers and audio mix.

Video:  per-shot normalized clips (frame layer = badge/outro card fading + sliding in)
        -> xfade transitions (timeline-preserving: every clip but the last is extended by the
           transition length, so shot i still starts at sum(d[:i]))
        -> animated ASS subtitles (karaoke from TTS word timestamps, keyword pop).
Audio:  narration placed on the global timeline + real BGM ducked under the voice
        (sidechaincompress) + whoosh/ding SFX -> loudnorm to -14 LUFS (short-video standard).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import STORAGE_DIR
from .bootstrap_assets import bgm_path, sfx_path
from .fonts import ensure_ass_font
from .media import probe, run_ffmpeg, short_hash
from .subtitles import SubLine, build_ass

MIN_TOTAL, MAX_TOTAL = 15.0, 30.0
TTS_OFFSET = 0.25
MAX_TEMPO = 1.15
XFADE = 0.35
BGM_GAIN = 0.55
RENDER_VERSION = 2
TRANSITIONS = {"fade", "fadeblack", "fadewhite", "dissolve", "smoothleft", "smoothup", "zoomin", "circleopen", "slideleft", "none"}
# xfade 'dissolve' is a random-pixel dissolve that reads as signal noise; older storyboards may still name it.
NOISY_TRANSITIONS = {"dissolve"}


@dataclass
class Segment:
    shot_id: str
    duration: float
    source: Path | None          # video clip or keyframe still
    source_key: str              # asset id used for caching
    is_still: bool
    overlay: Path | None         # frame layer (no subtitle); None when the shot has no badge/card
    tts: Path | None
    tts_duration: float = 0.0
    is_mock: bool = False
    subtitle: str = ""
    words: list = field(default_factory=list)       # [[text, start, end]] relative to the TTS clip
    keywords: list[str] = field(default_factory=list)
    transition: str = "fade"     # transition INTO this shot
    is_outro: bool = False
    fixed_still: bool = False


@dataclass
class RenderResult:
    path: Path
    duration: float
    warnings: list[str] = field(default_factory=list)
    is_mock: bool = False


def _norm_segment(seg: Segment, length: float, w: int, h: int, crf: int) -> Path:
    ov_key = seg.overlay.name if seg.overlay else "none"
    out = STORAGE_DIR / "cache" / f"seg_{short_hash(RENDER_VERSION, seg.source_key, length, w, h, crf, ov_key)}.mp4"
    if out.exists():
        return out
    base = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30"
    args: list[str] = []
    if seg.source is None:
        args += ["-f", "lavfi", "-i", f"color=c=0xEFE7DD:s={w}x{h}:r=30"]
    elif seg.fixed_still:
        args += ["-loop", "1", "-framerate", "30", "-i", str(seg.source)]
    elif seg.is_still:
        # gentle Ken Burns push-in so placeholder stills are not frozen frames
        args += ["-i", str(seg.source)]
        frames = int(length * 30) + 2
        base = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
                f"zoompan=z='min(zoom+0.0009,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps=30,setsar=1")
    else:
        args += ["-i", str(seg.source)]
        base += f",tpad=stop_mode=clone:stop_duration={length + 1}"
    if seg.overlay:
        args += ["-loop", "1", "-framerate", "30", "-i", str(seg.overlay)]
        delay, fade = (0.35, 0.45) if seg.is_outro else (0.15, 0.3)
        fc = (f"[0:v]{base}[v];[1:v]scale={w}:{h},format=rgba,fade=t=in:st={delay}:d={fade}:alpha=1[o];"
              f"[v][o]overlay=x=0:y='max(0,{int(h * 0.02)}*({delay + fade}-t)/{fade})':shortest=0,format=yuv420p[out]")
    else:
        fc = f"[0:v]{base},format=yuv420p[out]"
    tmp = out.with_suffix(".part.mp4")
    run_ffmpeg([
        *args, "-filter_complex", fc, "-map", "[out]", "-t", f"{length:.3f}", "-r", "30", "-an",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-video_track_timescale", "15360", str(tmp),
    ])
    tmp.replace(out)
    return out


def _audio_mix(segments: list[Segment], starts: list[float], total: float, bgm_id: str, out: Path,
               warnings: list[str]) -> None:
    inputs: list[str] = []
    filters: list[str] = []
    voice_labels: list[str] = []
    word_spans: list[tuple[float, float]] = []
    idx = 0
    for i, s in enumerate(segments):
        if not (s.tts and s.tts.exists()):
            continue
        avail = s.duration - TTS_OFFSET - 0.1
        tempo = 1.0
        if s.tts_duration > avail > 0:
            tempo = s.tts_duration / avail
            if tempo > MAX_TEMPO:
                warnings.append(f"镜头 {i + 1} 口播偏长（需 {tempo:.2f} 倍速），已限制为 {MAX_TEMPO} 倍，建议缩短文案")
                tempo = MAX_TEMPO
        delay = int((starts[i] + TTS_OFFSET) * 1000)
        inputs += ["-i", str(s.tts)]
        chain = f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo"
        if tempo > 1.001:
            chain += f",atempo={tempo:.3f}"
        chain += f",adelay={delay}|{delay}[t{idx}]"
        filters.append(chain)
        voice_labels.append(f"[t{idx}]")
        word_spans.append((starts[i], starts[i] + s.duration))
        idx += 1
    bgm_i = idx
    inputs += ["-stream_loop", "-1", "-i", str(bgm_path(bgm_id))]
    idx += 1
    filters.append(
        f"[{bgm_i}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{total:.3f},asetpts=N/SR/TB,"
        f"volume={BGM_GAIN},afade=t=in:st=0:d=0.8,afade=t=out:st={max(0, total - 1.8):.3f}:d=1.8[bgm]"
    )
    # SFX: soft whoosh on each transition, a "ding" when the price card lands
    sfx_labels = []
    for i in range(1, len(segments)):
        if segments[i].transition == "none":
            continue
        t_ms = int(max(0, starts[i] - 0.18) * 1000)
        inputs += ["-i", str(sfx_path("whoosh"))]
        filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.32,adelay={t_ms}|{t_ms}[s{idx}]")
        sfx_labels.append(f"[s{idx}]")
        idx += 1
    for i, s in enumerate(segments):
        if s.is_outro and s.overlay:
            t_ms = int((starts[i] + 0.45) * 1000)
            inputs += ["-i", str(sfx_path("ding"))]
            filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.42,adelay={t_ms}|{t_ms}[s{idx}]")
            sfx_labels.append(f"[s{idx}]")
            idx += 1

    if voice_labels:
        filters.append(
            f"{''.join(voice_labels)}amix=inputs={len(voice_labels)}:normalize=0:duration=longest,"
            f"apad=whole_dur={total:.3f},asplit=2[vo][sc]"
        )
        filters.append("[bgm][sc]sidechaincompress=threshold=0.03:ratio=7:attack=15:release=420:makeup=1[duck]")
        mix = ["[vo]", "[duck]", *sfx_labels]
    else:
        mix = ["[bgm]", *sfx_labels]
    filters.append(
        f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,atrim=0:{total:.3f}[a]"
    )
    run_ffmpeg([*inputs, "-filter_complex", ";".join(filters), "-map", "[a]", "-c:a", "aac", "-b:a", "160k",
                "-ac", "2", str(out)])


def render(segments: list[Segment], bgm_id: str, kind: str, out_path: Path, subtitle_style: str = "classic") -> RenderResult:
    if not segments:
        raise ValueError("没有可渲染的镜头")
    w, h, crf = (540, 960, 26) if kind == "preview" else (1080, 1920, 19)
    total = sum(s.duration for s in segments)
    warnings: list[str] = []
    if kind == "export" and not (MIN_TOTAL <= total <= MAX_TOTAL):
        raise ValueError(f"总时长 {total:.1f}s 不在 15–30 秒范围内")
    n = len(segments)
    starts, t = [], 0.0
    for s in segments:
        starts.append(t)
        t += s.duration
    trans = [s.transition if s.transition in TRANSITIONS and s.transition not in NOISY_TRANSITIONS else "fade" for s in segments]

    # 1) normalized clips; all but the last extended by the transition overlap
    parts = []
    for i, s in enumerate(segments):
        ext = XFADE if i < n - 1 and trans[i + 1] != "none" else 0.0
        parts.append(_norm_segment(s, s.duration + ext, w, h, crf))

    work = STORAGE_DIR / "cache" / f"work_{int(time.time() * 1000)}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        # 2) audio
        audio = work / "mix.m4a"
        _audio_mix(segments, starts, total, bgm_id, audio, warnings)

        # 3) subtitles (ASS, absolute timeline)
        lines = []
        for i, s in enumerate(segments):
            if not s.subtitle.strip():
                continue
            t0 = starts[i] + TTS_OFFSET
            words = [[wd[0], t0 + wd[1], t0 + wd[2]] for wd in (s.words or [])]
            start = (words[0][1] - 0.12) if words else starts[i] + 0.15
            end_voice = (words[-1][2] + 0.45) if words else starts[i] + s.duration - 0.2
            end = min(starts[i] + s.duration - 0.05, max(end_voice, start + 1.2))
            lines.append(SubLine(max(starts[i], start), end, s.subtitle, words, s.keywords))
        (work / "subs.ass").write_text(build_ass(lines, subtitle_style), encoding="utf-8")
        fonts_dir = ensure_ass_font()
        (work / "fonts").mkdir(exist_ok=True)
        font_link = work / "fonts" / "ShopFilmHeavy.ttf"
        if not font_link.exists():
            try:
                font_link.hardlink_to(fonts_dir / "ShopFilmHeavy.ttf")
            except OSError:
                import shutil
                shutil.copyfile(fonts_dir / "ShopFilmHeavy.ttf", font_link)

        # 4) video graph: xfade chain + ASS, mux audio
        inputs: list[str] = []
        for p in parts:
            inputs += ["-i", str(p)]
        audio_idx = len(parts)
        inputs += ["-i", str(audio)]
        fc, cur, acc = [], "[0:v]", 0.0
        for i in range(1, n):
            acc += segments[i - 1].duration
            if trans[i] == "none":
                fc.append(f"{cur}[{i}:v]concat=n=2:v=1:a=0[x{i}]")
            else:
                fc.append(f"{cur}[{i}:v]xfade=transition={trans[i]}:duration={XFADE}:offset={acc:.3f}[x{i}]")
            cur = f"[x{i}]"
        fc.append(f"{cur}ass=subs.ass:fontsdir=fonts,format=yuv420p[vout]")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(".part.mp4")
        run_ffmpeg([
            *inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", f"{audio_idx}:a",
            "-c:v", "libx264", "-preset", "veryfast" if kind == "preview" else "medium", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "copy", "-t", f"{total:.3f}", "-movflags", "+faststart",
            str(tmp.resolve()),
        ], cwd=work)
        tmp.replace(out_path)
    finally:
        for p in sorted(work.rglob("*"), reverse=True):
            p.unlink(missing_ok=True) if p.is_file() else p.rmdir()
        work.rmdir()

    actual = probe(out_path).get("duration", total)
    if kind == "export" and not (MIN_TOTAL - 0.2 <= actual <= MAX_TOTAL + 0.2):
        warnings.append(f"实际导出时长 {actual:.2f}s 与预期不符")
    return RenderResult(out_path, actual, warnings, any(s.is_mock for s in segments))
