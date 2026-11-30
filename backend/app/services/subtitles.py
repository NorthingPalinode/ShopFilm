"""Phone-safe ASS captions with timestamped karaoke and brand-accented keywords."""
from __future__ import annotations

import re
from colorsys import hsv_to_rgb
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import jieba
from PIL import Image

from ..framing import AspectRatio, LANDSCAPE, PORTRAIT, frame_size
from .fonts import ASS_FONT_FAMILY, font
from .providers.tts import norm_chars

W, H = 1080, 1920
MARGIN_L, MARGIN_R = 72, 196
MARGIN_V = round(H * 0.20)
LINE_WIDTH = W - MARGIN_R - MARGIN_L - 30
CAPTION_VERSION = 2

WHITE = "&H00FFFFFF&"
DIM = "&H40ECE9E6&"
OUTLINE = "&H00231B17&"
NO_LINE_START = "，。！？、；：,.!?;:…）)]】》」』”’％%"
NO_LINE_END = "（([【《「『“‘¥￥"
UNBREAKABLE = re.compile(
    r"(?:[¥￥]\s*)?\d+(?:,\d{3}(?!\d))*(?:[.．]\d+)?"
    r"(?:\s*(?:元|角|块|公斤|千克|毫克|克|毫升|升|杯|份|瓶|秒钟|秒|分钟|小时|天|折|度|"
    r"cm|mm|mg|kg|ml|km|m|g|l|[%％℃°]))?|[A-Za-z]+",
    re.IGNORECASE,
)


@dataclass
class SubLine:
    start: float                          # absolute timeline seconds
    end: float
    text: str
    words: list = field(default_factory=list)   # [[text, start, end]] absolute seconds (narration)
    keywords: list[str] = field(default_factory=list)


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return s.replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\n", " ")


def _pages(text: str, keywords: list[str], size: int, line_width: int = LINE_WIDTH) -> list[tuple[int, int, str]]:
    # libass measures the font against the ascender/descender box. Compare the glyph advances
    # at its effective size and leave extra horizontal room for the keyword's brief scale-up.
    f = font(round(size * 0.70), "black")
    spans = [m.span() for kw in keywords if kw for m in re.finditer(re.escape(kw), text)]
    spans.extend(m.span() for m in UNBREAKABLE.finditer(text))
    offset = 0
    for word in jieba.cut(text):
        spans.append((offset, offset + len(word)))
        offset += len(word)

    @lru_cache(maxsize=None)
    def width(first: int, last: int) -> float:
        return f.getlength(text[first:last].strip())

    protected = {i for a, b in spans if width(a, b) <= line_width for i in range(a + 1, b)}
    priorities = {}
    for index in range(1, len(text)):
        before, after = text[index - 1], text[index]
        if after in NO_LINE_START or before in NO_LINE_END or index in protected:
            continue
        if before in NO_LINE_START:
            priorities[index] = 0
        else:
            priorities[index] = 2 if before in "和与及" else 1

    def line_split(first: int, last: int) -> int | None:
        if width(first, last) <= line_width:
            return last
        fits = [i for i in range(first + 1, last)
                if i in priorities and width(first, i) <= line_width and width(i, last) <= line_width]
        return min(fits, key=lambda i: (priorities[i], abs(width(first, i) - width(i, last))), default=None)

    pages = []
    start = 0
    while start < len(text):
        end = len(text)
        split = line_split(start, end)
        if split is None:
            # Leave a readable phrase for the next page instead of filling both lines to their limit.
            middle = start + (end - start) * 0.62
            candidates = [(j, i) for j in range(start + 5, end - 4)
                          if j in priorities and (i := line_split(start, j)) is not None]
            if candidates:
                end, split = min(candidates, key=lambda p: (priorities[p[0]], abs(p[0] - middle)))
            else:
                fits = [j for j in range(start + 1, end) if width(start, j) <= line_width]
                # Fall back to a character cut only when no legal break fits on the line.
                end = split = next((j for j in reversed(fits) if j in priorities), fits[-1])
        page = text[start:split].strip()
        if split < end:
            page += "\n" + text[split:end].strip()
        pages.append((start, end, page))
        start = end
    return pages


def _keyword_mask(text: str, keywords: list[str]) -> list[bool]:
    mask = [False] * len(text)
    for kw in keywords:
        kw = (kw or "").strip()
        if len(kw) < 1:
            continue
        for m in re.finditer(re.escape(kw), text):
            for i in range(m.start(), m.end()):
                mask[i] = True
    return mask


def char_times(text: str, words: list) -> list[tuple[float, float]] | None:
    """Spread word timings over the display characters (punctuation gets zero length)."""
    if not words:
        return None
    if norm_chars(text) != norm_chars("".join(w[0] for w in words)):
        return None
    per_char: list[tuple[float, float]] = []
    for w_text, s, e in words:
        n = len(norm_chars(w_text))
        for k in range(n):
            per_char.append((s + (e - s) * k / n, s + (e - s) * (k + 1) / n))
    out, j = [], 0
    for ch in text:
        if norm_chars(ch) and j < len(per_char):
            out.append(per_char[j])
            j += 1
        else:
            prev = out[-1][1] if out else (per_char[0][0] if per_char else 0.0)
            out.append((prev, prev))
    return out


def product_accent(photo: Path | None) -> tuple[int, int, int] | None:
    """Pick a chromatic hue from the center of the drink's hero image."""
    if photo is None:
        return None
    try:
        with Image.open(photo) as image:
            w, h = image.size
            crop = image.crop((round(w * 0.29), round(h * 0.35), round(w * 0.71), round(h * 0.87)))
            sample = crop.convert("RGB").resize((48, 48), Image.Resampling.LANCZOS).convert("HSV")
    except OSError:
        return None
    buckets = [0.0] * 24
    pixels = iter(sample.tobytes())
    for index, (hue, saturation, value) in enumerate(zip(pixels, pixels, pixels)):
        if saturation >= 51 and value >= 46:
            x, y = index % 48, index // 48
            centrality = 1 - (abs(x - 23.5) + abs(y - 23.5)) / 56
            buckets[round(hue * 24 / 256) % 24] += centrality * (saturation / 255) ** 2
    if sum(buckets) < 12:
        return None
    peak = max(range(24), key=lambda i: buckets[i] + 0.45 * (buckets[i - 1] + buckets[(i + 1) % 24]))
    rgb = hsv_to_rgb(peak / 24, 0.63, 1.0)
    # The dark stroke carries background contrast, while a lifted fill keeps blue/purple readable too.
    return tuple(round(255 * (channel * 0.9 + 0.1)) for channel in rgb)


def _line_text(line: SubLine, text: str, style: str, key: str) -> str:
    mask = _keyword_mask(text, line.keywords)
    times = char_times(text, line.words)
    head = r"{\fad(90,130)\blur0.7}"
    if style == "pop":
        head = r"{\fad(65,105)\blur0.7}"
    elif style == "soft":
        head = r"{\fad(160,190)\blur1}"
    parts = [head]
    keyword_style = f"\\1c{key}\\2c{key}\\2a&H00&\\bord8"
    normal_style = f"\\1c{WHITE}\\2c{DIM}\\2a&H40&\\bord6"
    if not times:
        for ch, is_kw in zip(text, mask):
            if ch == "\n":
                parts.append(r"\N")
                continue
            parts.append("{" + (keyword_style if is_kw else normal_style) + "}" + _esc(ch))
        return "".join(parts)
    # karaoke: \kf durations are centiseconds counted from the event start
    # Quantize absolute times before subtracting so rounding cannot drift across a page.
    cursor = round(line.start * 100)
    pop = ""
    for ch, is_kw, (cs, ce) in zip(text, mask, times):
        if ch == "\n":
            parts.append(r"\N")
            continue
        first, last = round(cs * 100), round(ce * 100)
        gap = max(0, first - cursor)
        dur = max(0, last - max(first, cursor))
        tag = ""
        if gap:
            tag += f"{{\\k{gap}}}"
        if is_kw and not pop:
            rel = int(max(0.0, cs - line.start) * 1000)
            peak = 110 if style == "pop" else 106
            pop = f"\\t({rel},{rel + 95},\\fscx{peak}\\fscy{peak})\\t({rel + 95},{rel + 230},\\fscx100\\fscy100)"
        elif not is_kw:
            pop = ""
        tag += f"{{\\kf{dur}{keyword_style if is_kw else normal_style}\\fscx100\\fscy100{pop}}}"
        parts.append(tag + _esc(ch))
        cursor = max(cursor, last)
    return "".join(parts)


def build_ass(lines: list[SubLine], style: str = "classic", accent: tuple[int, int, int] = (239, 193, 133),
              *, aspect_ratio: AspectRatio = PORTRAIT) -> str:
    size = {"pop": 96, "soft": 86}.get(style, 92)
    w, h = frame_size(aspect_ratio)
    left, right, bottom = MARGIN_L, MARGIN_R, MARGIN_V
    if aspect_ratio == LANDSCAPE:
        size = round(size * 0.74)
        left, right, bottom = 144, 144, 86
    r, g, b = accent
    key = f"&H00{b:02X}{g:02X}{r:02X}&"
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{ASS_FONT_FAMILY},{size},{WHITE},{DIM},{OUTLINE},&H70000000&,0,0,0,0,100,100,0,0,1,6,5,2,{left},{right},{bottom},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for ln in lines:
        if not ln.text.strip() or ln.end - ln.start < 0.2:
            continue
        text = re.sub(r"\s+", " ", ln.text.strip())
        times = char_times(text, ln.words)
        pages = _pages(text, ln.keywords, size, w - left - right - 30)
        start = ln.start
        for first, last, page in pages:
            if last == len(text):
                end = ln.end
            elif times:
                next_char = last + int(text[last] == " ")
                end = min(ln.end, max(start, times[next_char][0]))
            else:
                cut = ln.start + (ln.end - ln.start) * last / len(text)
                end = min(ln.end, max(start + 0.2, cut))
            if end > start:
                words = [[text[i], *times[i]] for i in range(first, last)] if times else []
                item = SubLine(start, end, page, words, ln.keywords)
                events.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,{_line_text(item, page, style, key)}")
            start = end
    return head + "\n".join(events) + "\n"
