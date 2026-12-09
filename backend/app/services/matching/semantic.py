"""Semantic similarity behind one interface (PRD 9.2). Each embedder maps its raw cosine to a 0-1 score,
because different models produce very different cosine ranges."""
from collections import Counter
import logging
import math
import re

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)

STOP = set("""a an the and or of to in for on with at by from as is are be been being this that these those it its
we you our your they their will would can could should may might must about into over under than then there here
who what when where which while also such any all each other more most some no not only own same so too very
just do does did have has had having work working team teams role job using use used new etc including""".split())


def _tokens(text: str) -> Counter:
    return Counter(t for t in re.findall(r"[a-z][a-z0-9+#.]{2,}", text.lower()) if t not in STOP)


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class LexicalSimilarity:
    """No-dependency fallback: sublinear term-frequency cosine."""
    name = "lexical-v1"

    def score(self, a: str, b: str) -> float:
        ta, tb = _tokens(a), _tokens(b)
        vocab = list(ta.keys() | tb.keys())
        if not vocab:
            return 0.0
        va = [1 + math.log(ta[t]) if ta[t] else 0 for t in vocab]
        vb = [1 + math.log(tb[t]) if tb[t] else 0 for t in vocab]
        return min(1.0, _cos(va, vb) / 0.30)


class OllamaSimilarity:
    def __init__(self, url: str, model: str):
        self.url, self.model, self.name = url.rstrip("/"), model, f"ollama:{model}"

    def score(self, a: str, b: str) -> float:
        r = httpx.post(f"{self.url}/api/embed", json={"model": self.model, "input": [a[:8000], b[:8000]]}, timeout=60)
        r.raise_for_status()
        ea, eb = r.json()["embeddings"]
        return max(0.0, min(1.0, (_cos(ea, eb) - 0.45) / 0.35))


def get_similarity():
    s = get_settings()
    if s.embedder == "ollama":
        return OllamaSimilarity(s.ollama_url, s.ollama_embed_model)
    return LexicalSimilarity()


def similarity(a: str, b: str) -> tuple[float, str]:
    sim = get_similarity()
    try:
        return sim.score(a, b), sim.name
    except Exception as exc:  # model down: fall back, never block matching
        log.warning("Embedding failed, using lexical similarity: %s", type(exc).__name__)
        fb = LexicalSimilarity()
        return fb.score(a, b), fb.name
