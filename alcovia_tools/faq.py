"""FAQ search: audience filtering, superseded-entry removal, small keyword ranker."""
import re

_STOP = set("""a an and are as at be by can do does did for from get give has have how i in is it its
me my of on or our please should so tell that the their there this to us was we what when where
which who will with you your about any much many""".split())

# Query words people use that the FAQ phrases differently. Kept deliberately small.
_SYNONYMS = {
    "cost": ["payment", "fee"], "price": ["payment", "fee"], "fees": ["payment", "fee"],
    "pricing": ["payment"], "pay": ["payment"], "paid": ["payment"],
    "holiday": ["break"], "holidays": ["break"], "vacation": ["break"],
    "reach": ["contact"], "message": ["contact"], "switch": ["change"],
    "postpone": ["reschedule"], "move": ["reschedule"], "cancel": ["reschedule"],
    "length": ["long"], "duration": ["long"], "minutes": ["long"],
}


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s", "e"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def _tokens(text: str, expand: bool = False) -> list:
    words = [w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in _STOP]
    if expand:
        words += [x for w in words for x in _SYNONYMS.get(w, [])]
    return [_stem(w) for w in words]


def visible_faqs(faqs: list, role: str) -> list:
    """Drop entries the role may not see, then drop entries superseded by a newer one
    with the same question (the file holds old and new versions of the same policy)."""
    allowed = [f for f in faqs if f.get("audience", "all") == "all" or role == "coach"]
    newest = {}
    for f in allowed:
        key = " ".join(f["question"].lower().split())
        if key not in newest or f["updated_at"] > newest[key]["updated_at"]:
            newest[key] = f
    return list(newest.values())


def search(faqs: list, role: str, query: str, limit: int = 5) -> list:
    q_tokens = set(_tokens(query, expand=True))
    q_norm = " ".join(query.lower().split())
    scored = []
    for f in visible_faqs(faqs, role):
        in_q, in_cat, in_a = set(_tokens(f["question"])), set(_tokens(f["category"])), set(_tokens(f["answer"]))
        score = 3 * len(q_tokens & in_q) + 2 * len(q_tokens & in_cat) + len(q_tokens & in_a)
        if q_norm and q_norm.rstrip("?") in f["question"].lower():
            score += 5
        # Need a hit in the question/category, or two distinct hits in the answer.
        if (q_tokens & (in_q | in_cat)) or len(q_tokens & in_a) >= 2:
            scored.append((score, f["updated_at"], f))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [{"faq_id": f["faq_id"], "question": f["question"], "answer": f["answer"],
             "updated_at": f["updated_at"]} for _, _, f in scored[:limit]]
