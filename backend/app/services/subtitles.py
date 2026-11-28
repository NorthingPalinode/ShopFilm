"""Animated subtitles as ASS (rendered by libass inside FFmpeg).

- Karaoke fill driven by the TTS word timestamps (dim -> bright as each word is spoken).
- Keywords (price / promo / product name) are tinted caramel and "pop" when spoken.
- Each line enters with a short fade + scale-in instead of appearing as a static plate.
Layout follows overlay.py's safe zone: bottom 18% and right 15% are avoided.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .fonts import ASS_FONT_FAMILY
from .providers.tts import norm_chars

W, H = 1080, 1920
MARGIN_L, MARGIN_R = 80, 200
SUB_BOTTOM = int(H * 0.82) - 30          # baseline of the lowest subtitle line
MARGIN_V = H - SUB_BOTTOM

WHITE = "&H00FFFFFF&"
DIM = "&H70FFFFFF&"                      # unspoken words: white, ~44% transparent
KEY = "&H003FB4F5&"                      # caramel/amber (BGR) for keywords
OUTLINE = "&H00221A12&"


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


def _break(text: str) -> str:
    """Two balanced lines for long subtitles, preferring a comma break."""
    t = text.strip()
    if len(t) <= 11:
        return t
    mid = len(t) / 2
    commas = [i for i, ch in enumerate(t) if ch in "，,、；;：:！!？?" and 3 <= i < len(t) - 3]
    if commas:
        i = min(commas, key=lambda k: abs(k - mid))
        return t[: i + 1] + "\n" + t[i + 1:]
    i = int(round(mid))
    return t[:i] + "\n" + t[i:]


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


def _char_times(text: str, words: list) -> list[tuple[float, float]] | None:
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


def _line_text(line: SubLine, style: str = "classic") -> str:
    text = _break(line.text)
    mask = _keyword_mask(text, line.keywords)
    times = _char_times(text, line.words)
    head = r"{\fad(110,140)\fscx88\fscy88\t(0,170,\fscx100\fscy100)}"
    if style == "pop":
        head = r"{\fad(65,110)\fscx72\fscy72\t(0,130,\fscx109\fscy109)\t(130,210,\fscx100\fscy100)}"
    elif style == "soft":
        head = r"{\fad(210,230)}"
    parts = [head]
    if not times:
        for ch, is_kw in zip(text, mask):
            if ch == "\n":
                parts.append(r"\N")
                continue
            parts.append(("{\\1c" + KEY + "}" if is_kw else "{\\1c" + WHITE + "}") + _esc(ch))
        return "".join(parts)
    # karaoke: \kf durations are centiseconds counted from the event start
    cursor = line.start
    prev_kw = False
    for ch, is_kw, (cs, ce) in zip(text, mask, times):
        if ch == "\n":
            parts.append(r"\N")
            continue
        gap = max(0.0, cs - cursor)
        dur = max(0.0, ce - max(cs, cursor))
        tag = ""
        if gap >= 0.01:
            tag += f"{{\\k{round(gap * 100)}}}"
        color = KEY if is_kw else WHITE
        extra = ""
        if is_kw and not prev_kw:  # keyword run starts: pop when it is spoken
            rel = int(max(0.0, cs - line.start) * 1000)
            extra = f"\\t({rel},{rel + 120},\\fscx114\\fscy114)\\t({rel + 120},{rel + 280},\\fscx100\\fscy100)"
        elif prev_kw and not is_kw:  # run ended: stop the animation leaking into later text
            extra = "\\fscx100\\fscy100"
        tag += f"{{\\kf{max(1, round(dur * 100))}\\1c{color}{extra}}}"
        parts.append(tag + _esc(ch))
        cursor = max(cursor, ce)
        prev_kw = is_kw
    return "".join(parts)


def build_ass(lines: list[SubLine], style: str = "classic") -> str:
    size = {"pop": 78, "soft": 64}.get(style, 70)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{ASS_FONT_FAMILY},{size},{WHITE},{DIM},{OUTLINE},&H8C000000&,0,0,0,0,100,100,2,0,1,5.5,3,2,{MARGIN_L},{MARGIN_R},{MARGIN_V},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for ln in lines:
        if not ln.text.strip() or ln.end - ln.start < 0.2:
            continue
        events.append(f"Dialogue: 0,{_ts(ln.start)},{_ts(ln.end)},Sub,,0,0,0,,{_line_text(ln, style)}")
    return head + "\n".join(events) + "\n"
