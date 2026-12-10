import re
import unicodedata

_DIAC = str.maketrans({"đ": "dj", "Đ": "Dj"})


def fold(s: str) -> str:
    """Case-fold and strip diacritics (č→c, ž→z, đ→dj, µ→u)."""
    s = (s or "").translate(_DIAC).replace("µ", "u").replace("μ", "u")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().casefold()


def tokens(s: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", fold(s)) if t}
