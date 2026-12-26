"""The story quality gate: plain rules a person can check by eye. No AI, nothing hidden. Pure functions, no tables.

check(card) reads a card dict (title, body, type, acceptance, gates) and answers {rules: [{id, label, ok, hint}], passed, total, ok,
suggestion}. The suggestion is a sentence from the card's own description that no acceptance test covers yet; it is never invented.

A crew switches the gate on in #rules. While it is on, agents can't be offered or claim a card that fails (Trust.quality_stop);
people are never blocked, and a person can let one card through with a reason.
"""
import re

VAGUE = ("better", "faster", "nicer", "cleaner", "simpler", "improve", "improved", "improvement", "improvements", "optimise", "optimize",
         "enhance", "enhanced", "user-friendly", "intuitive", "robust", "seamless", "seamlessly", "properly", "various", "etc", "stuff",
         "modern", "appropriate", "appropriately", "as needed", "and so on")
FILLER = {"works", "it works", "works as described", "behaves as described", "as described", "tests pass", "all tests pass", "covered by a test",
          "has tests", "done", "looks good", "works on a phone", "criteria agreed with the crew", "no bugs", "works well", "it is done"}
SIGNAL = re.compile(r"\b(can|can't|cannot|must|should|shows?|sees?|gets?|returns?|never|always|only|at most|at least|when|after|every|until|"
                    r"without|refused?|hides?|opens?|plays?|stops?|starts?|replaces?|restores?|follows?|stores?|loses?)\b", re.I)
SMALL = set("a an and are as at be but by for from has have if in into is it its of on or so that the their them then there they this to was "
            "we when which will with you your".split())


def _words(s):
    return re.findall(r"[^\W_]+(?:['-][^\W_]+)*", (s or "").lower(), re.U)


def _key_words(s):
    return set(w for w in _words(s) if w not in SMALL and (len(w) > 2 or w.isdigit()))


def _plain(s):
    return " ".join(_words(s))


def testable(text):
    """Someone could look at it and say yes or no: four words or more, and not a stock phrase like "works as described"."""
    return len(_words(text)) >= 4 and _plain(text) not in FILLER


def vague_words(text):
    low = " %s " % _plain(text)
    return [w for w in VAGUE if " %s " % _plain(w) in low]


def suggest(card):
    """An acceptance test that seems to be missing, in the card's own words, or None."""
    have = [_key_words(a.get("text")) for a in card.get("acceptance") or []]

    def covered(sentence):
        w = _key_words(sentence)
        return not w or any(len(w & h) >= 0.6 * len(w) for h in have if h)
    best, top = None, 0
    for i, s in enumerate(re.split(r"(?<=[.!?])\s+|\n+", (card.get("body") or "")[:6000])):
        s = re.sub(r"^[\s#>*\-\d.)]*(?=\S)", "", s).strip() if not re.match(r"^\d+ \w", s.strip()) else s.strip()
        n = len(_words(s))
        if s.endswith("?") or re.match(r"as an? .+ i want", s.lower()) or not 4 <= n <= 32 or covered(s):   # the wish itself is no test
            continue
        score = 1 + (3 if re.search(r"\d", s) else 0) + (2 if SIGNAL.search(s) else 0) - i * 0.01
        if score > top:
            best, top = s.rstrip(".! "), score
    if best is None and card.get("type") == "bug" and not any(_key_words(card.get("title")) & h for h in have):
        best = "the steps in the report no longer cause this: %s" % (card.get("title") or "")
    if best is None and not have:
        best = "someone can see this working: %s" % (card.get("title") or "")
    return ("Check: " + best)[:200] if best else None


def check(card):
    title, body, acc = card.get("title") or "", (card.get("body") or "").strip(), card.get("acceptance") or []
    good = [a for a in acc if testable(a.get("text"))]
    vague = vague_words(title + " " + body)
    measured = any(re.search(r"\d", a.get("text") or "") for a in acc)
    clarity = (card.get("gates") or {}).get("clarity")
    rules = [
        ("title", "The title has 3 words or more", len(_words(title)) >= 3, "Say what changes, for whom or where."),
        ("why", "The description has 40 characters or more", len(body) >= 40, "Say what should happen and why. Name the place in the app or code."),
        ("test", "At least one acceptance test someone can answer with yes or no", bool(good),
         "\"Works as described\" doesn't count: say what you would look at, in 4 words or more."),
        ("vague", "No vague words, or a test with a number in it", not vague or measured,
         "Vague here: %s. Add a test with a number, like \"opens in under 2 seconds\"." % ", ".join(vague[:4]) if vague else ""),
        ("clear", "The Clarity gate isn't \"fuzzy\" or \"unknown\"", clarity is None or clarity <= 1, "Answer the open questions first, or make it a spike."),
    ]
    passed = len([r for r in rules if r[2]])
    return {"rules": [{"id": i, "label": l, "ok": bool(o), "hint": "" if o else h} for i, l, o, h in rules], "passed": passed, "total": len(rules),
            "ok": passed == len(rules), "suggestion": suggest(card)}


RULES = [r["label"] for r in check({})["rules"]]
