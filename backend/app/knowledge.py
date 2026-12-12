from __future__ import annotations

from sqlmodel import Session, select

from app.agent.signals import tfidf_scores, tokenize
from app.models import KnowledgeItem


def _as_dict(row: KnowledgeItem) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "title": row.title,
        "body": row.body,
        "pattern": row.pattern,
        "wrong_decision": row.wrong_decision,
        "right_decision": row.right_decision,
        "reason": row.reason,
        "authority_rank": row.authority_rank,
        "effective_date": row.effective_date,
        "owner": row.owner,
        "contradicts_id": row.contradicts_id,
        "version": row.version,
    }


def retrieve(session: Session, query: str, k: int = 5) -> dict:
    rows = session.exec(select(KnowledgeItem).where(KnowledgeItem.superseded_by == "")).all()
    active = [_as_dict(row) for row in rows]
    docs = [row for row in active if row["kind"] != "correction"]
    scored = tfidf_scores(query, docs)
    weighted = []
    for score, doc in scored:
        if score <= 0:
            continue
        weight = score * (1 + 0.05 * int(doc["authority_rank"]))
        weighted.append((weight, doc["effective_date"], round(score, 4), doc))
    weighted.sort(key=lambda item: (item[0], item[1]), reverse=True)
    hits = []
    for _weight, _date, score, doc in weighted[:k]:
        hits.append(
            {
                "id": doc["id"],
                "title": doc["title"],
                "kind": doc["kind"],
                "score": score,
                "authority_rank": doc["authority_rank"],
                "effective_date": doc["effective_date"],
                "owner": doc["owner"],
                "excerpt": doc["body"][:400],
                "contradicts_id": doc["contradicts_id"],
            }
        )
    by_id = {hit["id"]: hit for hit in hits}
    conflicts = []
    seen = set()
    for hit in hits:
        other = hit.get("contradicts_id") or ""
        if other in by_id and by_id[other]["authority_rank"] == hit["authority_rank"]:
            pair = tuple(sorted((hit["id"], other)))
            if pair in seen:
                continue
            seen.add(pair)
            conflicts.append(
                {
                    "a": pair[0],
                    "b": pair[1],
                    "note": f"Equal-authority conflict between {pair[0]} and {pair[1]}; not auto-resolved.",
                }
            )
    q_tokens = set(tokenize(query))
    corrections = []
    for row in active:
        if row["kind"] != "correction":
            continue
        pattern_tokens = set(tokenize(row["pattern"]))
        if not pattern_tokens:
            continue
        overlap = len(pattern_tokens & q_tokens) / len(pattern_tokens)
        if overlap >= 0.5:
            corrections.append(
                {
                    "id": row["id"],
                    "pattern": row["pattern"],
                    "wrong_decision": row["wrong_decision"],
                    "right_decision": row["right_decision"],
                    "reason": row["reason"],
                    "overlap": round(overlap, 4),
                }
            )
    return {"hits": hits, "corrections": corrections, "conflicts": conflicts}
