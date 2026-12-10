"""Vector retrieval over terminology tables (embeddings via Ollama /api/embed, e.g. bge-m3, multilingual).

Hybrid search = lexical ranking + vector ranking, merged with reciprocal rank fusion (RRF).
Index is cached per system in data/index/<system>.npz. Only terminology text is embedded, never patient data
(query text is a local code label such as 'HbA1c' or 'Glukoza').
"""
import hashlib
import os

import httpx
import numpy as np

import config

EMBED_URL = os.getenv("EMBED_URL", config.OLLAMA_URL)
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
INDEX_DIR = config.DATA / "index"
_cache: dict = {}


def enabled() -> bool:
    return os.getenv("RETRIEVAL", "lexical").lower() == "hybrid"


def embed(texts: list[str], batch: int = 64) -> np.ndarray:
    out = []
    for i in range(0, len(texts), batch):
        r = httpx.post(f"{EMBED_URL}/api/embed", json={"model": EMBED_MODEL, "input": texts[i:i + batch]}, timeout=300)
        r.raise_for_status()
        out.extend(r.json()["embeddings"])
    v = np.asarray(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def _doc(row: dict) -> str:
    return row["display"] + (" | " + "; ".join(row["synonyms"]) if row.get("synonyms") else "")


def index(system: str, rows: dict) -> tuple[list[str], np.ndarray]:
    codes = sorted(rows)
    docs = [_doc(rows[c]) for c in codes]
    key = hashlib.sha1(("\n".join(docs) + EMBED_MODEL).encode()).hexdigest()[:12]
    if (system, key) in _cache:
        return _cache[(system, key)]
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    f = INDEX_DIR / f"{system}-{key}.npz"
    if f.exists():
        vecs = np.load(f)["v"]
    else:
        vecs = embed(docs)
        np.savez_compressed(f, v=vecs)
    _cache[(system, key)] = (codes, vecs)
    return codes, vecs


def search(system: str, rows: dict, text: str, k: int = 20) -> list[tuple[str, float]]:
    codes, vecs = index(system, rows)
    q = embed([text])[0]
    sims = vecs @ q
    top = np.argsort(-sims)[:k]
    return [(codes[i], float(sims[i])) for i in top]


def rrf(*rankings: list[str], k: int = 60) -> list[str]:
    score: dict = {}
    for ranking in rankings:
        for pos, code in enumerate(ranking):
            score[code] = score.get(code, 0) + 1 / (k + pos + 1)
    return sorted(score, key=lambda c: -score[c])
