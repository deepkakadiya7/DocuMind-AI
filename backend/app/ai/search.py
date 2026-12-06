"""Hybrid retrieval over document chunks: BM25 (lexical) + TF-IDF cosine (semantic-ish),
fused with Reciprocal Rank Fusion. Used by search and by RAG question answering."""
from __future__ import annotations

import math
import re
from collections import Counter

TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("a an the of and or to in on for with by at from is are was were be this that it as".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP]


def chunk_text(text: str, size: int = 120, overlap_units: int = 1) -> list[str]:
    """Group lines/sentences into ~`size`-word chunks, overlapping by one unit,
    keeping line breaks so answers can be quoted precisely."""
    units = [u.strip() for u in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", text) if u.strip()]
    chunks, current, count = [], [], 0
    for unit in units:
        n = len(unit.split())
        if current and count + n > size:
            chunks.append("\n".join(current))
            current = current[-overlap_units:] if overlap_units else []
            count = sum(len(u.split()) for u in current)
        current.append(unit)
        count += n
    if current:
        chunks.append("\n".join(current))
    return chunks


def bm25_scores(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n = len(docs)
    avgdl = sum(len(d) for d in docs) / max(1, n)
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for q in query:
            if q not in tf:
                continue
            idf = math.log(1 + (n - df[q] + 0.5) / (df[q] + 0.5))
            s += idf * tf[q] * (k1 + 1) / (tf[q] + k1 * (1 - b + b * len(d) / max(1, avgdl)))
        scores.append(s)
    return scores


def hybrid_search(query: str, chunks: list[dict], top_k: int = 5) -> list[dict]:
    """chunks: [{"id", "document_id", "text", ...}] -> ranked copies with `score`."""
    if not chunks or not query.strip():
        return []
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    texts = [c["text"] for c in chunks]
    q_tokens = tokenize(query)
    bm25 = bm25_scores(q_tokens, [tokenize(t) for t in texts])
    try:
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        matrix = vec.fit_transform(texts + [query])
        dense = cosine_similarity(matrix[-1], matrix[:-1])[0].tolist()
    except ValueError:
        dense = [0.0] * len(texts)

    def ranks(scores):
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return {idx: r for r, idx in enumerate(order)}

    r1, r2 = ranks(bm25), ranks(dense)
    fused = []
    for i, c in enumerate(chunks):
        if bm25[i] <= 0 and dense[i] < 0.08:
            continue
        rrf = 1 / (60 + r1[i]) + 1 / (60 + r2[i])
        fused.append({**c, "score": round(rrf * 1000, 3), "bm25": round(bm25[i], 3), "cosine": round(dense[i], 3)})
    fused.sort(key=lambda x: -x["score"])
    return fused[:top_k]


def best_sentence(query: str, text: str) -> str:
    q = set(tokenize(query))
    units = [u.strip() for u in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", text) if len(u.strip()) > 3] or [text]
    df = Counter(t for u in units for t in set(tokenize(u)))
    return max(units, key=lambda u: (sum(1 / df[t] for t in q & set(tokenize(u))), -len(u)))
