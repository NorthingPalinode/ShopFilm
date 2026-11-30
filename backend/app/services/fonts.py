from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

from ..config import FONT_PATH, STORAGE_DIR

WEIGHTS = {"regular": 400, "medium": 500, "bold": 700, "black": 900}


@lru_cache(maxsize=64)
def font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT_PATH), size)
    try:
        f.set_variation_by_axes([WEIGHTS.get(weight, 400)])
    except Exception:
        pass
    return f


@lru_cache(maxsize=32)
def serif_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_PATH.with_name("NotoSerifSC-SemiBold.otf")), size)


def wrap_text(text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Greedy CJK-friendly wrapping by measured width."""
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if fnt.getlength(cur + ch) <= max_width:
                cur += ch
            else:
                if cur:
                    lines.append(cur)
                cur = ch
        lines.append(cur)
    return [ln for ln in lines if ln != ""] or [""]


def balanced_wrap(text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Subtitle wrapping: one line if it fits, else split at a comma or evenly (no orphan characters)."""
    text = text.strip()
    if fnt.getlength(text) <= max_width:
        return [text]
    for sep in ("，", ",", "。", "！", "？", " "):
        i = text.find(sep)
        if 0 < i < len(text) - 1:
            a, b = text[: i + 1].rstrip(" "), text[i + 1 :].strip()
            if a.endswith("，") or a.endswith(","):
                a = a[:-1]
            if fnt.getlength(a) <= max_width and fnt.getlength(b) <= max_width:
                return [a, b]
    mid = (len(text) + 1) // 2
    a, b = text[:mid], text[mid:]
    if fnt.getlength(a) <= max_width and fnt.getlength(b) <= max_width:
        return [a, b]
    return wrap_text(text, fnt, max_width)


# ---------------------------------------------------------------- ASS / libass fonts
ASS_FONT_DIR = STORAGE_DIR / "cache" / "fonts"
ASS_FONT_FAMILY = "ShopFilm Heavy"


def ensure_ass_font() -> Path:
    """libass cannot pick weights of a variable font, so instance a static Black (900) cut once."""
    out = ASS_FONT_DIR / "ShopFilmHeavy.ttf"
    if out.exists():
        return ASS_FONT_DIR
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    ASS_FONT_DIR.mkdir(parents=True, exist_ok=True)
    f = instancer.instantiateVariableFont(TTFont(str(FONT_PATH)), {"wght": 900})
    name = f["name"]
    for rec in list(name.names):
        if rec.nameID in (1, 4, 16):
            name.setName(ASS_FONT_FAMILY, rec.nameID, rec.platformID, rec.platEncID, rec.langID)
        elif rec.nameID == 6:
            name.setName("ShopFilmHeavy", rec.nameID, rec.platformID, rec.platEncID, rec.langID)
        elif rec.nameID in (2, 17):
            name.setName("Regular", rec.nameID, rec.platformID, rec.platEncID, rec.langID)
    tmp = out.with_suffix(".part.ttf")
    f.save(str(tmp))
    tmp.replace(out)
    return ASS_FONT_DIR
