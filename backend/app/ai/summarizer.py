"""Extractive summarisation with TextRank over TF-IDF sentence similarity."""
from __future__ import annotations

import re

import numpy as np


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n{1,}", text)
    return [p.strip() for p in parts if 25 <= len(p.strip()) <= 600]


def textrank(sentences: list[str], damping: float = 0.85, iters: int = 50) -> np.ndarray:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    matrix = TfidfVectorizer(stop_words="english").fit_transform(sentences)
    sim = cosine_similarity(matrix)
    np.fill_diagonal(sim, 0)
    row_sums = sim.sum(axis=1, keepdims=True)
    row_sums[row_sums == 0] = 1
    transition = sim / row_sums
    scores = np.ones(len(sentences)) / len(sentences)
    for _ in range(iters):
        scores = (1 - damping) / len(sentences) + damping * transition.T @ scores
    return scores


def summarize(text: str, max_sentences: int = 3) -> tuple[str, list[str]]:
    """Return (summary, key_points). Summary keeps sentences in original order."""
    sentences = split_sentences(text)
    if not sentences:
        clean = " ".join(text.split())
        return clean[:300], []
    if len(sentences) <= max_sentences:
        return " ".join(sentences), sentences[:5]
    try:
        scores = textrank(sentences)
    except ValueError:  # empty vocabulary
        return " ".join(sentences[:max_sentences]), sentences[:5]
    top = sorted(np.argsort(-scores)[:max_sentences])
    summary = " ".join(sentences[i] for i in top)
    key_points = [sentences[i] for i in np.argsort(-scores)[:5]]
    return summary, key_points
