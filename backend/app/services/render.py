"""Preview / export rendering. Both use the same timeline, layers and audio mix.

Video:  per-shot normalized clips with restrained grading, motion and animated advertising layers
        -> xfade transitions (timeline-preserving: every clip but the last is extended by the
           transition length, so shot i still starts at sum(d[:i]))
        -> animated ASS subtitles (karaoke from TTS word timestamps, keyword pop).
Audio:  narration + ducked BGM + recipe and transition SFX -> loudnorm to -14 LUFS.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageChops, ImageStat

from ..config import MAX_SHOT_SECONDS, MAX_TOTAL, MIN_SHOT_SECONDS, MIN_TOTAL, STORAGE_DIR
from ..framing import AspectRatio, PORTRAIT, frame_size
from . import director, shop
from .bootstrap_assets import bgm_path, sfx_path
from .fonts import ensure_ass_font
from .media import FFMPEG, FFmpegError, probe, run_ffmpeg, short_hash
from .overlay import Layer, brand_palette, hook_layers, price_layer, read_metadata
from .subtitles import SubLine, build_ass, char_times, product_accent

TTS_OFFSET = 0.25
VOICE_LEAD, VOICE_TAIL = 0.12, 0.23
FPS = 30
MAX_TEMPO = 1.15
XFADE = 0.35
BGM_GAIN = 0.55
RENDER_VERSION = 11
HOOK_SECONDS = 2.05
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
    voice_aligned: bool = False
    recipe_sfx: tuple[str, float] | None = None
    use_native_audio: bool = False
    slow_factor: float = 1.0     # >1 stretches video clip smoothly (e.g. 1.22 for slow-mo pour shots)

    @property
    def voice_offset(self) -> float:
        return VOICE_LEAD if self.voice_aligned else TTS_OFFSET


@dataclass
class RenderResult:
    path: Path
    duration: float
    warnings: list[str] = field(default_factory=list)
    is_mock: bool = False


@dataclass(frozen=True)
class ClipMotion:
    mean_step: float
    peak_step: float
    peak_local_second: float
    peak_drift: float

    @property
    def needs_push(self) -> bool:
        return (self.mean_step < 1.8 and self.peak_step < 3.5
                and self.peak_local_second < 20.5 and self.peak_drift < 25.0)


@lru_cache(maxsize=128)
def clip_motion(source: Path, source_key: str, duration: float) -> ClipMotion | None:
    """Measure grayscale movement in the cut, including localized action and accumulated camera drift."""
    width, height, fps = 90, 160, 6
    try:
        result = subprocess.run(
            [FFMPEG, "-v", "error", "-threads", "2", "-i", str(source), "-an", "-vf",
             f"fps={fps},scale={width}:{height}:flags=area,format=gray",
             "-t", str(duration), "-f", "rawvideo", "-threads", "1", "pipe:1"],
            capture_output=True, check=True, timeout=15,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    stride = width * height
    frames = [Image.frombytes("L", (width, height), result.stdout[i:i + stride])
              for i in range(0, len(result.stdout) - stride + 1, stride)]
    if len(frames) < 2:
        return None
    steps = []
    peak_local, peak_drift = 0.0, 0.0
    for i, frame in enumerate(frames[1:], 1):
        steps.append(ImageStat.Stat(ImageChops.difference(frame, frames[i - 1])).mean[0])
        peak_drift = max(peak_drift, ImageStat.Stat(ImageChops.difference(frame, frames[0])).mean[0])
        second = ImageChops.difference(frame, frames[max(0, i - fps)])
        for y in range(0, height, 40):
            for x in range(0, width, 30):
                peak_local = max(peak_local, ImageStat.Stat(second.crop((x, y, x + 30, y + 40))).mean[0])
    return ClipMotion(sum(steps) / len(steps), max(steps), peak_local, peak_drift)


def _voice_tempo(seg: Segment) -> float:
    avail = seg.duration - seg.voice_offset - (VOICE_TAIL if seg.voice_aligned else 0.1)
    return seg.tts_duration / avail if seg.tts_duration > avail > 0 else 1.0


def _offer_cue(segments: list[Segment], facts: dict) -> tuple[int, float]:
    patterns = []
    if num := director.price_number(facts.get("price")):
        forms = director._cn_int(int(num)) if num.isdigit() and len(num) <= 4 else []
        variants = "|".join(map(re.escape, [num, *forms]))
        patterns.append(rf"(?<![\d.])(?:[¥￥]\s*(?:{variants})(?![\d.])|(?:{variants})\s*(?:元|块))")
    if promo := (facts.get("promo") or "").strip().removeprefix("新品").strip():
        patterns.append(re.escape(promo))
    for pattern in patterns:
        for i, seg in enumerate(segments):
            if (times := char_times(seg.subtitle, seg.words)) and (match := re.search(pattern, seg.subtitle)):
                return i, seg.voice_offset + times[match.start()][0] / min(MAX_TEMPO, _voice_tempo(seg))
    # The storyboard ends on the product. Use that shot when there is no timed offer in the voice.
    i = len(segments) - 1
    return i, 0.45


def _post_layers(segments: list[Segment], color: str, card_frame: Path | None,
                 aspect_ratio: AspectRatio) -> tuple[list[list[Layer]], float | None]:
    canvas = (0, 0, *frame_size(aspect_ratio))
    metadata = [read_metadata(s.overlay, "film") if s.overlay else {} for s in segments]
    facts = next((item for item in reversed(metadata) if item), {})
    layers: list[list[Layer]] = [[] for _ in segments]
    product_shots = [s for s in segments if s.shot_id != "shop-card"]
    if not product_shots:
        return layers, None

    hook_end = min(HOOK_SECONDS, product_shots[0].duration)
    has_hook = bool((facts.get("name") or "").strip())
    price, promo = ((facts.get(k) or "").strip() for k in ("price", "promo"))
    offer_index, cue = -1, None
    if price or promo:
        offer_index, cue = _offer_cue(product_shots, facts)
        duration = product_shots[offer_index].duration
        cue = min(max(0.12, cue), duration - 0.55)
        if offer_index == 0 and has_hook:
            cue = max(cue, min(hook_end + 0.05, duration - 0.55))
            hook_end = min(hook_end, cue)
        layers[offer_index].append(price_layer(price, promo, color, cue, min(duration, cue + 2.55)))
    if has_hook:
        layers[0][0:0] = hook_layers(facts, color, hook_end, aspect_ratio=aspect_ratio)
    for i, (seg, info) in enumerate(zip(segments, metadata)):
        if seg.shot_id == "shop-card" and seg.source:
            layers[i] = shop.card_layers(seg.source, facts, card_frame, aspect_ratio=aspect_ratio)
        elif seg.overlay and not info:
            layers[i].append(Layer(seg.overlay, canvas, 0.15, seg.duration))
        elif badge := (info.get("badge") or "").strip():
            is_offer = (price and director.price_number(badge) == director.price_number(price)
                        and bool(director.price_number(price))) or (promo and badge in promo)
            if not info.get("outro") and not is_offer and i != offer_index:
                start = hook_end if i == 0 and facts.get("name") else 0.15
                if seg.duration - start > 0.35:
                    layers[i].append(Layer(seg.overlay, canvas, start, seg.duration))
    offer_time = sum(seg.duration for seg in product_shots[:offer_index]) + cue if cue is not None else None
    return layers, offer_time


def _norm_segment(seg: Segment, length: float, w: int, h: int, crf: int, layers: list[Layer],
                  moving_backdrop: bool = False) -> Path:
    slow = round(seg.slow_factor, 2) if (not seg.is_still and seg.slow_factor > 1.01) else 1.0
    layer_key = [(layer.path.name, layer.box, layer.start, layer.end, layer.rise, layer.intro_scale) for layer in layers]
    cache_key = short_hash(RENDER_VERSION, seg.source_key, seg.duration, length, w, h, crf, layer_key, slow, moving_backdrop)
    out = STORAGE_DIR / "cache" / f"seg_{cache_key}.mp4"
    if out.exists():
        return out
    base = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1"
    scale_factor = min(w, h) / 1080
    frames = round(length * FPS) + 2
    zoom_frames = max(1, seg.duration * FPS - 1)
    center = f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s={w}x{h}:fps={FPS},setsar=1"
    args: list[str] = []
    if seg.source is None:
        args += ["-f", "lavfi", "-i", f"color=c=0xEFE7DD:s={w}x{h}:r=30"]
        base += ",fps=30"
    elif seg.fixed_still:
        args += ["-i", str(seg.source)]
        if moving_backdrop:
            # The photo is blurred already. Animate the backdrop at preview resolution, then scale once for composition.
            bw, bh = (w, h) if scale_factor <= 0.5 else (w // 2, h // 2)
            zoom_center = center.replace(f"s={w}x{h}", f"s={bw}x{bh}")
            base = (f"zoompan=z='1+0.065*min(on/{zoom_frames:.3f},1)':d={frames}:{zoom_center},"
                    f"scale={w}:{h}:flags=bilinear")
        else:
            base += f",fps=30,tpad=stop_mode=clone:stop_duration={length}"
    elif seg.is_still:
        # gentle Ken Burns push-in so placeholder stills are not frozen frames
        args += ["-i", str(seg.source)]
        base = (f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
                f"zoompan=z='1+0.06*min(on/{zoom_frames:.3f},1)':d={frames}:{center}")
    else:
        args += ["-i", str(seg.source)]
        if slow > 1.01:
            base += f",setpts={slow:.3f}*PTS"
        base += f",fps=30,tpad=stop_mode=clone:stop_duration={length + 1}"
        motion = clip_motion(seg.source, seg.source_key, round(seg.duration / slow, 2))
        if motion and motion.needs_push:
            base += f",zoompan=z='1+0.05*min(on/{zoom_frames:.3f},1)':d=1:{center}"
        # Luma-only unsharp mask using a small Gaussian kernel and a 25% edge boost.
        base += ",format=yuv420p,convolution=0m='-1 -2 -1 -2 76 -2 -1 -2 -1':0rdiv=0.015625"
    if seg.source and not seg.fixed_still:
        # Two levels of chroma warmth, with luminance and highlight contrast kept intact.
        base += ",format=yuv420p,lut=u='max(16,val-2)':v='min(240,val+2)'"
    fc = [f"[0:v]{base},format=yuv420p[v0]"]
    for i, layer in enumerate(layers, 1):
        args += ["-i", str(layer.path)]
        x, y, bw, bh = (round(v * scale_factor / 2) * 2 for v in layer.box)
        # Static alpha can repeat its final frame through overlay's framesync instead of being recomputed.
        alpha_length = min(length, layer.end if layer.end is not None else layer.start + 0.25)
        if layer.intro_scale != 1.0 and layer.end is None:
            alpha_length = min(length, layer.start + 0.40)
        alpha = (f"[{i}:v]scale={bw}:{bh}:flags=area,format=yuva420p,fps=30,"
                 f"tpad=stop_mode=clone:stop_duration={alpha_length},fade=t=in:st={layer.start:.4f}:d=0.20:alpha=1")
        if layer.end is not None:
            alpha += f",fade=t=out:st={layer.end - 0.18:.4f}:d=0.18:alpha=1"
        # Ease-out with a short overshoot. The layer stays on integer chroma-safe pixels.
        q = f"(clip((t-{layer.start:.4f})/0.36,0,1)-1)"
        ease = f"(2.7*pow({q},3)+1.7*pow({q},2))"
        left = str(x)
        pos = f"{y}-{round(layer.rise * scale_factor)}*{ease}"
        if layer.intro_scale != 1.0:
            scale = f"1+{1.0 - layer.intro_scale:.3f}*{ease}"
            alpha += f",scale=w='2*round(iw*({scale})/2)':h='2*round(ih*({scale})/2)':flags=bilinear:eval=frame"
            left = f"{x}+({bw}-overlay_w)/2"
            pos += f"+({bh}-overlay_h)/2"
        fc.append(f"{alpha}[o{i}]")
        enable = f"between(t,{layer.start:.4f},{(layer.end or length):.4f})"
        fc.append(f"[v{i - 1}][o{i}]overlay=x='{left}':y='{pos}':enable='{enable}'[v{i}]")
    tmp = out.with_suffix(f".{uuid4().hex}.part.mp4")
    try:
        run_ffmpeg([
            *args, "-filter_complex_threads", "4", "-filter_complex", ";".join(fc),
            "-map", f"[v{len(layers)}]", "-t", f"{length:.3f}", "-r", "30", "-an",
            "-c:v", "libx264", "-preset", "superfast", "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-video_track_timescale", "15360", str(tmp),
        ])
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def _native_audio(seg: Segment) -> Path | None:
    if not (seg.use_native_audio and seg.source and not seg.is_still):
        return None
    window = (f"aresample=44100:first_pts=0,atrim=duration={seg.duration:.3f},"
              "highpass=f=80,lowpass=f=12000,aformat=channel_layouts=stereo")
    out = STORAGE_DIR / "cache" / f"native_{short_hash(RENDER_VERSION, seg.source_key, seg.duration)}.wav"
    if out.is_file():
        return out
    args = ["-i", str(seg.source), "-map", "0:a:0"]
    try:
        stats = run_ffmpeg(["-loglevel", "info", *args, "-af", f"{window},volumedetect", "-f", "null", "-"])
        mean = re.search(r"mean_volume: (-?[\d.]+) dB", stats)
        peak = re.search(r"max_volume: (-?[\d.]+) dB", stats)
        samples = re.search(r"n_samples: (\d+)", stats)
        if not mean or not peak or not samples or float(mean[1]) < -50:
            return None
        # RMS normalization with a peak ceiling preserves the impact of short, sharp sounds.
        gain = min(-23 - float(mean[1]), -3 - float(peak[1]))
        actual = min(seg.duration, int(samples[1]) / (44100 * 2))
        fade = min(0.04, actual / 2)
        filters = (f"{window},volume={gain:.2f}dB,afade=t=in:d={fade:.3f},"
                   f"afade=t=out:st={actual - fade:.3f}:d={fade:.3f}")
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{uuid4().hex}.part.wav")
        try:
            run_ffmpeg([*args, "-af", filters, "-ac", "2", "-c:a", "pcm_s16le", str(tmp)])
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
    except FFmpegError:
        return None
    return out


def _audio_mix(segments: list[Segment], starts: list[float], total: float, bgm_id: str, out: Path,
               warnings: list[str], offer_time: float | None = None) -> None:
    inputs: list[str] = []
    filters: list[str] = []
    voice_labels: list[str] = []
    idx = 0
    for i, s in enumerate(segments):
        if not (s.tts and s.tts.exists()):
            continue
        tempo = _voice_tempo(s)
        if tempo > MAX_TEMPO:
            warnings.append(f"镜头 {i + 1} 口播偏长（需 {tempo:.2f} 倍速），已限制为 {MAX_TEMPO} 倍，建议缩短文案")
            tempo = MAX_TEMPO
        delay = round((starts[i] + s.voice_offset) * 1000)
        inputs += ["-i", str(s.tts)]
        chain = f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo"
        if tempo > 1.001:
            chain += f",atempo={tempo:.3f}"
        chain += f",adelay={delay}|{delay}[t{idx}]"
        filters.append(chain)
        voice_labels.append(f"[t{idx}]")
        idx += 1
    bgm_i = idx
    inputs += ["-stream_loop", "-1", "-i", str(bgm_path(bgm_id))]
    idx += 1
    filters.append(
        f"[{bgm_i}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{total:.3f},asetpts=N/SR/TB,"
        f"volume={BGM_GAIN},afade=t=in:st=0:d=0.8,afade=t=out:st={max(0, total - 1.8):.3f}:d=1.8[bgm]"
    )
    # SFX: a recipe sound takes the place of the incoming whoosh.
    sfx_labels = []
    for i, s in enumerate(segments):
        if not s.recipe_sfx:
            continue
        native = _native_audio(s)
        name, offset = s.recipe_sfx
        offset = 0.0 if native else min(offset, s.duration / 2)
        length = s.duration - offset
        t_ms = round((starts[i] + offset) * 1000)
        inputs += ["-i", str(native or sfx_path(name))]
        filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=duration={length:.3f},"
                       f"volume=0.45,adelay={t_ms}|{t_ms}[s{idx}]")
        sfx_labels.append(f"[s{idx}]")
        idx += 1
    for i in range(1, len(segments)):
        if segments[i].transition == "none" or segments[i].recipe_sfx:
            continue
        t_ms = int(max(0, starts[i] - 0.18) * 1000)
        inputs += ["-i", str(sfx_path("whoosh"))]
        filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.32,adelay={t_ms}|{t_ms}[s{idx}]")
        sfx_labels.append(f"[s{idx}]")
        idx += 1
    if offer_time is not None:
        t_ms = round(offer_time * 1000)
        inputs += ["-i", str(sfx_path("ding"))]
        filters.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.42,adelay={t_ms}|{t_ms}[s{idx}]")
        sfx_labels.append(f"[s{idx}]")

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


def render(segments: list[Segment], bgm_id: str, kind: str, out_path: Path, subtitle_style: str = "classic",
           *, aspect_ratio: AspectRatio = PORTRAIT, caption_photo: Path | None = None) -> RenderResult:
    if not segments:
        raise ValueError("没有可渲染的镜头")
    w, h = frame_size(aspect_ratio, 540, 960) if kind == "preview" else frame_size(aspect_ratio)
    crf = 26 if kind == "preview" else 19
    total = round(sum(s.duration for s in segments), 6)
    warnings: list[str] = []
    if kind == "export":
        if not MIN_TOTAL <= total <= MAX_TOTAL:
            raise ValueError(f"总时长 {total:.1f}s 不在 15–30 秒范围内")
        if any(not MIN_SHOT_SECONDS <= s.duration <= MAX_SHOT_SECONDS for s in segments if s.shot_id != "shop-card"):
            raise ValueError(f"每个镜头时长须为 {MIN_SHOT_SECONDS}–{MAX_SHOT_SECONDS} 秒")
    n = len(segments)
    starts, t = [], 0.0
    for s in segments:
        starts.append(t)
        t += s.duration
    trans = [s.transition if s.transition in TRANSITIONS and s.transition not in NOISY_TRANSITIONS else "fade" for s in segments]
    card = next((s.source for s in segments if s.shot_id == "shop-card" and s.source), None)
    profile = read_metadata(card, "shop") if card else {}
    color = (profile or shop.load()).get("brand_color", "")
    last_product = next((s for s in reversed(segments) if s.shot_id != "shop-card"), None)
    card_frame = (shop.product_frame(last_product.source, last_product.source_key, last_product.is_still)
                  if profile and last_product else None)
    layers, offer_time = _post_layers(segments, color, card_frame, aspect_ratio)

    # 1) normalized clips; all but the last extended by the transition overlap
    parts = []
    for i, s in enumerate(segments):
        has_next_xfade = i < n - 1 and trans[i + 1] != "none"
        ext = XFADE if has_next_xfade else 0.0
        moving_backdrop = bool(s.shot_id == "shop-card" and s.source and card_frame)
        normalized = s
        if moving_backdrop:
            photo = shop.photo_backdrop(s.source, card_frame, color, s.is_mock, aspect_ratio=aspect_ratio)
            normalized = replace(s, source=photo, source_key=photo.stem)
        parts.append(_norm_segment(normalized, s.duration + ext, w, h, crf, layers[i], moving_backdrop))

    work = STORAGE_DIR / "cache" / f"work_{uuid4().hex}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        # 2) audio
        audio = work / "mix.m4a"
        _audio_mix(segments, starts, total, bgm_id, audio, warnings, offer_time)

        # 3) subtitles (ASS, absolute timeline)
        lines = []
        for i, s in enumerate(segments):
            if not s.subtitle.strip():
                continue
            t0 = starts[i] + s.voice_offset
            tempo = min(MAX_TEMPO, _voice_tempo(s))
            words = [[wd[0], t0 + wd[1] / tempo, t0 + wd[2] / tempo] for wd in (s.words or [])]
            start = (words[0][1] - 0.12) if words else starts[i] + 0.15
            speech_tail = max(words[-1][2] if words else 0.0, (t0 + s.tts_duration / tempo) if s.tts_duration else 0.0)
            end_voice = (speech_tail + 0.35) if (words or s.tts_duration) else starts[i] + s.duration - 0.2
            end = min(starts[i] + s.duration - 0.05, max(end_voice, start + 1.2))
            lines.append(SubLine(max(starts[i], start), end, s.subtitle, words, s.keywords))
        accent = product_accent(caption_photo) or brand_palette(color)[1]
        ass = build_ass(lines, subtitle_style, accent, aspect_ratio=aspect_ratio)
        (work / "subs.ass").write_text(ass, encoding="utf-8")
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
                # concat uses a microsecond time base. Restore the clips' time base for any later xfade.
                fc.append(f"{cur}[{i}:v]concat=n=2:v=1:a=0,fps={FPS},settb=1/15360[x{i}]")
            else:
                fc.append(f"{cur}[{i}:v]xfade=transition={trans[i]}:duration={XFADE}:offset={acc:.3f}[x{i}]")
            cur = f"[x{i}]"
        fc.append(f"{cur}ass=subs.ass:fontsdir=fonts,format=yuv420p[vout]")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(".part.mp4")
        run_ffmpeg([
            *inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", f"{audio_idx}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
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
