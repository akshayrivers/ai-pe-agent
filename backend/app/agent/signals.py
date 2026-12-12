"""Deterministic intake hints. These scores are not a classification."""

from __future__ import annotations

import math
import re
from collections import Counter

BUG_RE = re.compile(r"not working|error|wrong|incorrect|not matching|slow", re.I)
FEATURE_RE = re.compile(r"\bneed\b|option to|should be able|\badd\b", re.I)
CONFIG_RE = re.compile(r"not allowed|after \d+ ?(pm|am)|limit|blocked|permission", re.I)
ENHANCE_RE = re.compile(r"improve|faster|better|enhance", re.I)
TIME_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b", re.I)
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
MODULES = ("dashboard", "dialer", "whatsapp", "reports", "collections", "agent")


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def tfidf_scores(query: str, docs: list[dict]) -> list[tuple[float, dict]]:
    tokenized = [(doc, tokenize(f"{doc.get('title', '')} {doc.get('body', '')}")) for doc in docs]
    df: Counter[str] = Counter()
    for _, toks in tokenized:
        for term in set(toks):
            df[term] += 1
    n = max(len(docs), 1)
    q = tokenize(query)
    scored: list[tuple[float, dict]] = []
    for doc, toks in tokenized:
        if not toks:
            scored.append((0.0, doc))
            continue
        tf = Counter(toks)
        score = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log((1 + n) / (1 + df[term])) + 1
            score += (tf[term] / len(toks)) * idf
        scored.append((score, doc))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored


def analyze(text: str, corpus: list[dict]) -> dict:
    bug = 0.15
    feature = 0.10
    enhancement = 0.05
    config_ops = 0.10
    if BUG_RE.search(text or ""):
        bug += 0.55
    if FEATURE_RE.search(text or ""):
        feature += 0.50
    if CONFIG_RE.search(text or ""):
        config_ops += 0.55
    if ENHANCE_RE.search(text or ""):
        enhancement += 0.35
        feature += 0.15
    modules = [name for name in MODULES if re.search(rf"\b{name}\b", text or "", re.I)]
    times = TIME_RE.findall(text or "")
    dates = DATE_RE.findall(text or "")
    numbers = NUMBER_RE.findall(text or "")[:12]
    ranked = tfidf_scores(text or "", corpus)[:5]
    duplicates = [
        {"id": doc.get("id", ""), "score": round(score, 4), "title": doc.get("title", "")}
        for score, doc in ranked
        if score > 0
    ]
    duplicate = 0.05
    if duplicates and duplicates[0]["score"] >= 0.35:
        duplicate = min(0.9, duplicates[0]["score"])
    return {
        "priors": {
            "bug": round(bug, 4),
            "feature": round(feature, 4),
            "enhancement": round(enhancement, 4),
            "config_ops": round(config_ops, 4),
            "duplicate": round(duplicate, 4),
        },
        "entities": {
            "modules": modules,
            "times": times,
            "numbers": numbers,
            "dates": dates,
        },
        "duplicate_candidates": duplicates,
    }
