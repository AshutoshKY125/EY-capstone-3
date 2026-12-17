"""Compares three retrieval variants on ten questions: is the right passage first, and is it in the top four?"""
import json

from azure.search.documents.models import VectorizedQuery

from agents.core.base import _search_client, embedder

QUESTIONS = [
    ("When can I visit someone in the ICU?", "Intensive care unit"), ("Can I bring my 8 year old to see grandma?", "Children and illness"),
    ("Where do I leave my car?", "Parking and access"), ("What papers do I bring to my first visit?", "Booking a visit"),
    ("How soon must I ask for cashless cover before surgery?", "Cashless admission"), ("Which block has the bone doctor?", "Block B"),
    ("warfarin together with ibuprofen", "Warfarin interactions"), ("highest daily amount of paracetamol for adults", "Adult dose ranges: pain"),
    ("oxygen level 91 percent, how urgent", "Vital signs that raise urgency"), ("what must be attached to an inpatient claim", "Extra documents")]


def main() -> None:
    score = {v: [0, 0] for v in ("keyword", "vector", "hybrid")}
    for question, expected in QUESTIONS:
        vector = [VectorizedQuery(vector=embedder().embed_query(question), k_nearest_neighbors=4, fields="vector")]
        for variant, text, vectors in (("keyword", question, None), ("vector", None, vector), ("hybrid", question, vector)):
            hits = [h["source"] for h in _search_client().search(text, vector_queries=vectors, top=4, select=["source"])]
            score[variant][0] += bool(hits) and expected in hits[0]
            score[variant][1] += any(expected in h for h in hits)
    print(json.dumps({v: {"first": a, "top_4": b, "questions": len(QUESTIONS)} for v, (a, b) in score.items()}, indent=2))


if __name__ == "__main__":
    main()
