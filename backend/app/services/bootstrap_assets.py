"""Generate built-in placeholder assets on first start.

- Demo product photos: program-drawn latte illustrations (3:4, like phone photos).
  Replace assets/demo/latte_*.jpg with real photos before submission.
- BGM: real tracks by Kevin MacLeod (incompetech.com), CC BY 4.0, shipped in assets/bgm/.
"""
from __future__ import annotations

import array
import math
import random
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ..config import ASSETS_DIR, STORAGE_DIR
from .media import run_ffmpeg

DEMO_DIR = ASSETS_DIR / "demo"
BGM_DIR = ASSETS_DIR / "bgm"


def _bgm_excerpt(track_id: str, title: str, mood: str, tags: list[str], original: str, isrc: str) -> dict:
    author = "Kevin MacLeod (incompetech.com)"
    return {
        "id": track_id,
        "title": title,
        "mood": mood,
        "tags": tags,
        "author": author,
        "license": f"“{original}” {author} · CC BY 4.0 · 60 秒节选，已调整响度",
        "source_url": f"https://incompetech.com/music/royalty-free/index.html?isrc={isrc}",
        "file": f"{track_id}.m4a",
    }


# Real royalty-free music (CC BY 4.0, credit required — see AboutDialog / export notes).
BGM_TRACKS = [
    {
        "id": "warm_cafe",
        "title": "暖调咖啡馆 · Bossa",
        "mood": "温暖、松弛的咖啡馆氛围",
        "tags": ['温暖', '咖啡', '治愈', '舒缓'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Bossa Antigua” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "warm_cafe.m4a",
    },
    {
        "id": "cozy_acoustic",
        "title": "温柔治愈 · 原声吉他",
        "mood": "温柔、治愈、慢节奏",
        "tags": ['温柔', '治愈', '舒缓', '甜品'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Wholesome” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "cozy_acoustic.m4a",
    },
    {
        "id": "bright_lemon",
        "title": "明亮轻快",
        "mood": "清新明亮、轻快",
        "tags": ['清新', '明亮', '轻快', '夏日'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Easy Lemon” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "bright_lemon.m4a",
    },
    {
        "id": "light_campus",
        "title": "元气节奏",
        "mood": "阳光、有活力、节奏感",
        "tags": ['元气', '校园', '活力', '快节奏'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Life of Riley” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "light_campus.m4a",
    },
    {
        "id": "carefree",
        "title": "俏皮活泼",
        "mood": "俏皮、无忧无虑",
        "tags": ['俏皮', '可爱', '活泼'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Carefree” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "carefree.m4a",
    },
    {
        "id": "happy_alley",
        "title": "街角趣味",
        "mood": "轻松幽默、有点小调皮",
        "tags": ['趣味', '轻松', '街头'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Happy Alley” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "happy_alley.m4a",
    },
    {
        "id": "lobby_jazz",
        "title": "慵懒爵士",
        "mood": "慵懒、质感、高级",
        "tags": ['爵士', '质感', '高级', '夜晚'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Lobby Time” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "lobby_jazz.m4a",
    },
    {
        "id": "lounge_elevator",
        "title": "轻柔 Lounge",
        "mood": "柔和背景、不抢戏",
        "tags": ['柔和', '背景', '简约'],
        "author": "Kevin MacLeod (incompetech.com)",
        "license": "“Local Forecast - Elevator” Kevin MacLeod (incompetech.com) · Licensed under Creative Commons: By Attribution 4.0",
        "file": "lounge_elevator.m4a",
    },
    _bgm_excerpt("calm_piano", "静谧钢琴", "慢速独奏钢琴，适合留白和安静旁白",
                 ["钢琴", "安静", "舒缓", "留白"], "Calmant", "USUAN1100859"),
    _bgm_excerpt("soft_daylight", "柔光慢拍", "轻柔舒缓，适合窗光和商品细节",
                 ["柔光", "慢节奏", "手作", "细节"], "Bathed in the Light", "USUAN1100308"),
    _bgm_excerpt("cheery_morning", "清晨小店", "钢琴与钟琴轻跳，适合开店和上新",
                 ["开业", "清晨", "上新", "钟琴"], "Cheery Monday", "USUAN1700065"),
    _bgm_excerpt("samba_daylight", "日光桑巴", "明快的拉丁律动，适合夏日和街边快拍",
                 ["桑巴", "拉丁", "夏日", "律动"], "Samba Isobel", "USUAN1700071"),
    _bgm_excerpt("mellow_vibes", "低调颤音琴", "颤音琴和低音轻轻律动，给产品展示和旁白留空间",
                 ["颤音琴", "低调", "展示", "旁白"], "Backed Vibes (clean)", "USUAN1100479"),
    _bgm_excerpt("late_night_lofi", "夜色电子氛围", "慢速合成器与轻打击乐，适合夜间慢镜",
                 ["电子", "氛围", "夜晚", "松弛"], "Sincerely", "USUAN1900016"),
    _bgm_excerpt("upbeat_groove", "动感放克快剪", "贝斯和吉他节拍鲜明，适合促销与快速切镜",
                 ["放克", "快剪", "促销", "节拍"], "Rocket Power", "USUAN1600038"),
    _bgm_excerpt("playful_strings", "俏皮拨弦", "轻巧的管弦律动，适合趣味开场和小反转",
                 ["管弦", "拨弦", "俏皮", "小反转"], "Monkeys Spinning Monkeys", "USUAN1400011"),
]


def bgm_path(bgm_id: str) -> Path:
    for t in BGM_TRACKS:
        if t["id"] == bgm_id:
            return BGM_DIR / t["file"]
    return BGM_DIR / BGM_TRACKS[0]["file"]


# ---------------------------------------------------------------- images
def _vgradient(size, top, bottom):
    w, h = size
    img = Image.new("RGB", size, top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    return img


def _wood(size, rnd):
    img = _vgradient(size, (214, 182, 146), (186, 148, 108))
    d = ImageDraw.Draw(img)
    w, h = size
    for _ in range(70):
        y = rnd.randint(0, h)
        shade = rnd.randint(-18, 10)
        col = (196 + shade, 160 + shade, 120 + shade)
        d.line([(0, y), (w, y + rnd.randint(-6, 6))], fill=col, width=rnd.randint(1, 3))
    return img.filter(ImageFilter.GaussianBlur(1.2))


def _draw_side_latte(path: Path):
    rnd = random.Random(7)
    W, H = 1080, 1440
    img = _vgradient((W, H), (250, 243, 232), (238, 224, 204))
    # window light patch
    light = Image.new("L", (W, H), 0)
    ImageDraw.Draw(light).polygon([(620, 0), (1080, 0), (1080, 700), (760, 900)], fill=90)
    img.paste((255, 250, 240), mask=light.filter(ImageFilter.GaussianBlur(60)))
    table_top = 1010
    img.paste(_wood((W, H - table_top), rnd), (0, table_top))

    # shadow
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).ellipse([300, 1190, 840, 1290], fill=120)
    img.paste((120, 90, 60), mask=sh.filter(ImageFilter.GaussianBlur(28)))

    cx, top_y, bot_y, top_w, bot_w = 540, 420, 1230, 460, 380
    glass = [(cx - top_w // 2, top_y), (cx + top_w // 2, top_y), (cx + bot_w // 2, bot_y), (cx - bot_w // 2, bot_y)]
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(glass, fill=255)

    def half_w(y):
        t = (y - top_y) / (bot_y - top_y)
        return (top_w + (bot_w - top_w) * t) / 2

    fill = Image.new("RGB", (W, H))
    fd = ImageDraw.Draw(fill)
    layers = [
        (470, 540, (250, 244, 234), (246, 238, 226)),   # foam
        (540, 820, (238, 224, 204), (226, 204, 176)),   # oat milk
        (820, 950, (214, 172, 120), (168, 112, 62)),    # blend
        (950, 1230, (150, 94, 46), (110, 66, 30)),      # espresso
    ]
    for y0, y1, c0, c1 in layers:
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0)
            c = tuple(round(c0[i] + (c1[i] - c0[i]) * t) for i in range(3))
            fd.line([(0, y), (W, y)], fill=c)
    liquid_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(liquid_mask).rectangle([0, 470, W, H], fill=255)
    lm = Image.composite(mask, Image.new("L", (W, H), 0), liquid_mask)
    img.paste(fill.filter(ImageFilter.GaussianBlur(6)), mask=lm)

    d = ImageDraw.Draw(img, "RGBA")
    # foam top ellipse + osmanthus
    d.ellipse([cx - half_w(470) + 6, 448, cx + half_w(470) - 6, 500], fill=(252, 247, 238, 255))
    for _ in range(46):
        x = rnd.uniform(cx - half_w(470) + 40, cx + half_w(470) - 40)
        y = rnd.uniform(456, 494)
        r = rnd.uniform(4, 8)
        d.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=(232, 160, 50, 255))
    # glass rim & highlights
    d.line(glass + [glass[0]], fill=(255, 255, 255, 120), width=4)
    d.ellipse([cx - top_w // 2, top_y - 22, cx + top_w // 2, top_y + 22], outline=(255, 255, 255, 170), width=4)
    d.line([(cx - top_w // 2 + 40, top_y + 40), (cx - bot_w // 2 + 34, bot_y - 60)], fill=(255, 255, 255, 110), width=16)
    d.line([(cx + top_w // 2 - 70, top_y + 70), (cx + bot_w // 2 - 60, top_y + 300)], fill=(255, 255, 255, 70), width=8)
    # condensation droplets
    for _ in range(40):
        y = rnd.uniform(560, 1180)
        x = rnd.uniform(cx - half_w(y) + 20, cx + half_w(y) - 20)
        r = rnd.uniform(2, 5)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 120))
    # scattered osmanthus on table
    for _ in range(26):
        x, y = rnd.uniform(120, 960), rnd.uniform(1260, 1400)
        r = rnd.uniform(5, 9)
        d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=(226, 150, 44, 255))
    img.save(path, quality=92)


def _draw_top_latte(path: Path):
    rnd = random.Random(11)
    W, H = 1080, 1440
    img = _wood((W, H), rnd)
    d = ImageDraw.Draw(img, "RGBA")
    cx, cy = 540, 700
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).ellipse([cx - 330, cy - 300, cx + 360, cy + 380], fill=130)
    img.paste((110, 80, 50), mask=sh.filter(ImageFilter.GaussianBlur(30)))
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([cx - 320, cy - 320, cx + 320, cy + 320], fill=(250, 248, 244, 255))
    d.ellipse([cx - 270, cy - 270, cx + 270, cy + 270], fill=(236, 216, 186, 255))
    # latte art swirl
    for i in range(7):
        r = 210 - i * 28
        col = (250, 244, 232, 255) if i % 2 == 0 else (206, 160, 108, 255)
        d.ellipse([cx - r, cy - r + i * 10, cx + r, cy + r - i * 4], fill=col)
    for _ in range(60):
        a, rr = rnd.uniform(0, math.tau), rnd.uniform(0, 230)
        x, y = cx + rr * math.cos(a), cy + rr * math.sin(a)
        r = rnd.uniform(4, 8)
        d.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=(232, 158, 46, 255))
    # coffee beans
    for _ in range(9):
        x, y = rnd.uniform(140, 940), rnd.uniform(1120, 1360)
        d.ellipse([x - 26, y - 18, x + 26, y + 18], fill=(92, 56, 30, 255))
        d.line([(x - 18, y), (x + 18, y)], fill=(60, 34, 16, 255), width=4)
    img.save(path, quality=92)


# ---------------------------------------------------------------- audio
SR = 32000


def _note_freq(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _synth_track(chords: list[list[int]], chord_len: float, arp_step: float, seconds: float, seed: int) -> array.array:
    rnd = random.Random(seed)
    n = int(SR * seconds)
    buf = [0.0] * n
    # pads
    t_chord = 0.0
    ci = 0
    while t_chord < seconds:
        chord = chords[ci % len(chords)]
        start = int(t_chord * SR)
        length = int(chord_len * SR)
        for note in chord:
            f = _note_freq(note)
            for k in range(length):
                i = start + k
                if i >= n:
                    break
                tt = k / SR
                env = min(1.0, tt / 0.6) * min(1.0, (chord_len - tt) / 0.5)
                buf[i] += 0.045 * env * math.sin(math.tau * f * (t_chord + tt))
        # bass
        fb = _note_freq(chord[0] - 12)
        for k in range(length):
            i = start + k
            if i >= n:
                break
            tt = k / SR
            env = math.exp(-1.2 * tt)
            buf[i] += 0.10 * env * math.sin(math.tau * fb * tt)
        # arpeggio (electric-piano-ish)
        steps = int(chord_len / arp_step)
        for s in range(steps):
            note = chord[s % len(chord)] + (12 if rnd.random() < 0.35 else 0)
            f = _note_freq(note)
            a0 = start + int(s * arp_step * SR)
            dur = int(min(1.4, chord_len) * SR)
            for k in range(dur):
                i = a0 + k
                if i >= n:
                    break
                tt = k / SR
                env = math.exp(-3.2 * tt) * min(1.0, tt / 0.004)
                buf[i] += 0.07 * env * (math.sin(math.tau * f * tt) + 0.25 * math.sin(math.tau * 2 * f * tt))
        t_chord += chord_len
        ci += 1
    peak = max(1e-6, max(abs(x) for x in buf))
    fade = int(1.0 * SR)
    out = array.array("h")
    for i, x in enumerate(buf):
        g = 0.55 / peak
        if i < fade:
            g *= i / fade
        out.append(int(max(-1, min(1, x * g)) * 32767))
    return out


def _write_bgm(target: Path, chords, chord_len, arp_step, seed):
    wav = STORAGE_DIR / "cache" / (target.stem + ".wav")
    wav.parent.mkdir(parents=True, exist_ok=True)
    samples = _synth_track(chords, chord_len, arp_step, 32.0, seed)
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.tobytes())
    run_ffmpeg(["-i", str(wav), "-ac", "2", "-ar", "44100", "-c:a", "aac", "-b:a", "160k", str(target)])
    wav.unlink(missing_ok=True)


SFX_DIR = STORAGE_DIR / "cache" / "sfx"
RECORDED_SFX_DIR = ASSETS_DIR / "sfx"
# Procedurally synthesized sound effects (no third-party copyright).
SFX_SPECS = {
    "whoosh": ["-f", "lavfi", "-i", "anoisesrc=color=pink:d=0.55:a=0.5",
               "-af", "highpass=f=400,lowpass=f=5000,afade=t=in:d=0.32:curve=exp,afade=t=out:st=0.32:d=0.23,volume=0.9"],
    "pop": ["-f", "lavfi", "-i", "aevalsrc='0.7*sin(2*PI*(520+900*exp(-t*28))*t)*exp(-t*16)':d=0.28:s=44100"],
    "ding": ["-f", "lavfi", "-i",
             "aevalsrc='0.45*sin(2*PI*1318.5*t)*exp(-t*5)+0.25*sin(2*PI*2637*t)*exp(-t*7)+0.15*sin(2*PI*1975.5*t)*exp(-t*6)':d=1.1:s=44100"],
    "ice_clink": ["-f", "lavfi", "-i", "anoisesrc=color=white:d=0.38:a=0.6",
                  "-f", "lavfi", "-i", "aevalsrc='(0.35*sin(2*PI*2450*t)+0.18*sin(2*PI*3260*t))*exp(-t*32)':d=0.38:s=44100",
                  "-filter_complex", "[0:a]highpass=f=500,lowpass=f=3500,afade=t=out:st=0.015:d=0.25:curve=exp[n];[n][1:a]amix=inputs=2:normalize=0"],
    "splash": ["-f", "lavfi", "-i", "anoisesrc=color=pink:d=0.46:a=0.85",
               "-af", "highpass=f=300,lowpass=f=3200,afade=t=in:d=0.025,afade=t=out:st=0.06:d=0.39:curve=exp,volume=1.8"],
    "glass_lift": ["-f", "lavfi", "-i",
                   "aevalsrc='(0.44*sin(2*PI*260*t)+0.21*sin(2*PI*920*t)+0.14*sin(2*PI*2050*t))*exp(-t*33)':d=0.24:s=44100"],
}


def sfx_path(name: str) -> Path:
    recording = RECORDED_SFX_DIR / f"{name}.wav"
    if recording.is_file():
        return recording
    out = SFX_DIR / f"{name}.wav"
    if not out.exists():
        SFX_DIR.mkdir(parents=True, exist_ok=True)
        run_ffmpeg([*SFX_SPECS[name], "-ac", "2", "-ar", "44100", str(out)])
    return out


def ensure_builtin_assets() -> None:
    from .fonts import ensure_ass_font

    for name in SFX_SPECS:
        sfx_path(name)
    ensure_ass_font()
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    if not (DEMO_DIR / "latte_1.jpg").exists():
        _draw_side_latte(DEMO_DIR / "latte_1.jpg")
    if not (DEMO_DIR / "latte_2.jpg").exists():
        _draw_top_latte(DEMO_DIR / "latte_2.jpg")
