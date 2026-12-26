"""One story, two agents: both build it apart, the receipts go side by side, and a person picks one.

The card stays as attempt A; a copy becomes attempt B. Both carry cards.guard["attempt"] = {group, side, other, by, at, picked}.
Each agent works its own card with the normal rules (WIP limits, budget, quality gate), and both must be handed in before anyone picks.
Picking approves one card. The other gets the status "closed" (Not picked): it is not Done, so it adds nothing to throughput, velocity or
forecasts; its cost still counts as spent, and the reports say how many finished attempts weren't used.
"""
import secrets

import anvil.server
from anvil import tables
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Cards
from . import Metrics
from . import Pack
from . import Receipts
from . import Trust

FEATURE = "Giving one story to two agents"


def info(c):
    return Trust.guard(c).get("attempt")


def undecided(c):
    a = info(c)
    return a if a and not a.get("picked") else None


def pair(t, c):
    """(attempt A, attempt B) for a card in a comparison; a deleted card is None."""
    a = info(c)
    other = app_tables.cards.get(team=t, number=a["other"])
    if other is not None and (info(other) or {}).get("group") != a["group"]:
        other = None
    return (c, other) if a["side"] == "A" else (other, c)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def start_compare(card_id, agent_a, agent_b):
    c, t, me, role = M.card_access(card_id)
    Trust.lock(t)
    if not Pack.on(t):
        return Pack.locked(FEATURE)
    if c["status"] not in ("backlog", "ready"):
        return C.fail("Start a comparison before work begins: the card has to be in Backlog or Ready.")
    if info(c):
        return C.fail("%s already is part of a comparison." % M.card_key(c))
    human = Trust.human_reason(t, c)
    if human:
        return C.fail("%s is for people only: %s." % (M.card_key(c), human))
    if c["blocked"]:
        return C.fail("%s is blocked. Clear that first." % M.card_key(c))
    a, b = C.row_by_id(app_tables.agents, agent_a), C.row_by_id(app_tables.agents, agent_b)
    if a is None or b is None or a["team"] != t or b["team"] != t:
        return C.fail("Pick two agents of this crew.")
    if a == b:
        return C.fail("Pick two different agents.")
    if not a["active"] or not b["active"]:
        return C.fail("%s is paused. Resume it first or pick another agent." % (a if not a["active"] else b)["name"])
    if not (c["acceptance"] or []):
        return C.fail("Write at least one acceptance test first, so both attempts are judged by the same thing.")
    group, at, by = secrets.token_hex(6), C.iso(C.now()), C.name_of(me)
    g = Trust.guard(c)
    size = {"points": c["points"], "points_src": c["points_src"]}
    keep = {k: g[k] for k in ("budget", "override", "files", "told_by") if k in g}
    twin = Cards.new_card(t, c["title"], user=me, body=c["body"], type=c["type"], priority=c["priority"], points=None, points_src=None,   # so the sprint doesn't count the story twice
                          gates=c["gates"], acceptance=[dict(x, done=False) for x in c["acceptance"] or []], labels=c["labels"], links=c["links"], epic=c["epic"], sprint=c["sprint"],
                          status="ready", rank=(c["rank"] or 0) + 0.5, assignee_agent=b, is_demo=bool(t["is_demo"]),
                          guard=dict(keep, attempt=dict(size, group=group, side="B", other=c["number"], by=by, at=at, picked=None)))
    c.update(assignee_agent=a, assignee_user=None, updated=C.now())
    Trust.put(c, attempt=dict(size, group=group, side="A", other=twin["number"], by=by, at=at, picked=None))
    if c["status"] == "backlog":
        Cards.apply_move(c, "ready", user=me)
    M.log(t, "compare", "%s gave this story to two agents: %s here, %s on %s." % (by, a["name"], b["name"], M.card_key(twin)), card=c, user=me)
    M.log(t, "compare", "Second attempt at %s, for %s." % (M.card_key(c), b["name"]), card=twin, user=me)
    return C.ok(key=M.card_key(c), other=M.card_key(twin))


def _close(t, c, me, text):
    """Close an attempt nobody will merge. It leaves the sprint and the epic, so no total counts it twice."""
    c.update(status="closed", sprint=None, epic=None, blocked=False, blocked_reason="", moved_at=C.now(), updated=C.now(), column=None)
    Receipts.moved(c, "review", "closed", user=me, outcome="not_picked")
    M.log(t, "compare", text, card=c, user=me)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def pick_attempt(card_id, note=""):
    """card_id: the attempt to keep. It must be handed in; the other one may still be running."""
    c, t, me, role = M.card_access(card_id)
    Trust.lock(t)   # two people picking different attempts would write the two cards in opposite order: a deadlock
    a = undecided(c)
    if a is None:
        return C.fail("%s isn't waiting for a pick any more. Reload the page." % M.card_key(c))
    if c["status"] not in ("review", "done"):
        return C.fail("%s isn't handed in yet." % M.card_key(c))
    left, right = pair(t, c)
    other = right if a["side"] == "A" else left
    note = C.text(note, 500, multiline=True)
    key, by = M.card_key(c), C.name_of(me)
    Trust.put(c, attempt=dict(a, picked=c["number"], picked_by=by, picked_at=C.iso(C.now()), note=note))
    if a["side"] == "B":
        c.update(points=a.get("points"), points_src=a.get("points_src"))
    if c["status"] == "review":
        Cards.apply_move(c, "done", user=me)
    M.log(t, "compare", "%s picked this attempt%s" % (by, ": " + note if note else "."), card=c, user=me)
    if other is not None:
        Trust.put(other, attempt=dict(info(other), picked=c["number"], picked_by=by, picked_at=C.iso(C.now()), note=note))
        name = other["assignee_agent"]["name"] if other["assignee_agent"] is not None else "everyone"
        if not c["source"] and other["source"]:   # a request or feedback follows the attempt that shipped
            src, other["source"] = other["source"], None
            c["source"] = src
            Trust.put(c, prepsto=Trust.guard(other).get("prepsto"))
        for r in app_tables.requests.search(card=other):
            r["card"] = c
        _close(t, other, me, "%s picked the other attempt, %s. One of the two had to be chosen, so this one is closed and nothing needs redoing. Thank you, %s.%s" %
               (by, key, name, " The reason: " + note if note else ""))
    return C.ok(message="%s is Done. The other attempt is closed as Not picked." % key)


@anvil.server.callable(require_user=True)
@tables.in_transaction
def cancel_compare(card_id):
    """Call it off: attempt A goes on as a normal card, attempt B is closed."""
    c, t, me, role = M.card_access(card_id)
    Trust.lock(t)
    if undecided(c) is None:
        return C.fail("There is no open comparison on this card.")
    left, right = pair(t, c)
    if left is None:
        left, right = right, None
    Trust.put(left, attempt=None)
    if right is not None:
        Trust.put(right, attempt=dict(info(right), picked=left["number"], picked_by=C.name_of(me), picked_at=C.iso(C.now()), note="The comparison was called off."))
        _close(t, right, me, "%s called the comparison off, so this attempt is closed. The story goes on as %s." % (C.name_of(me), M.card_key(left)))
    M.log(t, "compare", "%s called the comparison off." % C.name_of(me), card=left, user=me)
    return C.ok(key=M.card_key(left))


# ------------------------------------------------------------------------------------------- the page
def _side(c):
    """One attempt with everything the table compares. Hours run from the claim to the hand-in."""
    subs = sorted(app_tables.events.search(card=c, kind="submit"), key=lambda e: e["created"], reverse=True)
    rec, acc = Receipts.newest(c), c["acceptance"] or []
    back = len(Cards.review_feedback(c))
    hours = Metrics._hours(c["started"], c["review_at"]) if c["started"] and c["review_at"] else None
    return {"id": c.get_id(), "key": M.card_key(c), "status": c["status"], "status_text": M.STATUS_LABEL.get(c["status"], c["status"]), "side": info(c)["side"],
            "agent": M.person(None, c["assignee_agent"]), "summary": (subs[0]["text"] or "") if subs else "", "receipt": rec, "hours": round(hours, 1) if hours is not None else None,
            "acc_done": len([x for x in acc if x.get("done")]), "acc_total": len(acc), "sent_back": back, "links": c["links"] or [], "handed_in": c["status"] in ("review", "done") or bool(rec),
            "can_pick": undecided(c) is not None and c["status"] in ("review", "done")}


def table(sides):
    """Rows {label, a, b}: the same questions for both, "not reported" where nobody answered."""
    def cell(s, lid):
        got = [x for x in (s["receipt"] or {}).get("lines") or [] if x["id"] == lid]
        if not got:
            return "Not handed in yet"
        name = {"agent": "agent", "github": "GitHub", "board": "AutoAgile"}
        return "\n".join(x["text"] + (" (%s)" % name[x["source"]] if x["source"] in name else "") for x in got)
    rows = [("Files changed", "files"), ("Tests", "tests"), ("Cost", "cost"), ("Reviewed by", "review")]
    out = [{"label": label, "cells": [cell(s, lid) if s else "" for s in sides]} for label, lid in rows]
    out.insert(3, {"label": "Claim to hand-in", "cells": ["" if not s else "Not handed in yet" if s["hours"] is None else "%g hours" % s["hours"] if s["hours"] >= 1 else "under an hour" for s in sides]})
    out.insert(0, {"label": "Acceptance tests", "cells": ["" if not s else "%d of %d ticked by the agent" % (s["acc_done"], s["acc_total"]) for s in sides]})
    out.append({"label": "Sent back", "cells": ["" if not s else "never" if not s["sent_back"] else "once" if s["sent_back"] == 1 else "%d times" % s["sent_back"] for s in sides]})
    return out


def view(t, c):
    left, right = pair(t, c)
    base, a = left or right, info(c)
    sides = [_side(x) if x is not None else None for x in (left, right)]
    return {"title": base["title"], "body": base["body"] or "", "acceptance": base["acceptance"] or [], "sides": sides, "rows": table(sides),
            "by": a["by"], "at": a["at"], "picked": "%s-%s" % (t["key"], a["picked"]) if a.get("picked") else None, "picked_by": a.get("picked_by"), "note": a.get("note") or ""}


def pairs(t):
    """Every comparison once, open ones first."""
    out = []
    for c in app_tables.cards.search(team=t):
        a = info(c)
        if a and (a["side"] == "A" or pair(t, c)[0] is None):
            left, right = pair(t, c)
            both = [x for x in (left, right) if x is not None]
            out.append({"key": M.card_key(c), "title": c["title"], "open": not a.get("picked"), "at": a["at"],
                        "agents": [x["assignee_agent"]["name"] if x["assignee_agent"] is not None else "nobody" for x in both],
                        "in": len([x for x in both if x["status"] in ("review", "done", "closed")]), "picked": "%s-%s" % (t["key"], a["picked"]) if a.get("picked") else None})
    out.sort(key=lambda x: str(x["at"]), reverse=True)
    out.sort(key=lambda x: not x["open"])
    return out


@anvil.server.callable(require_user=True)
def get_compare(team_id, key=None):
    t, me, role = M.access(team_id)
    c = M.card_by_key(t, key) if key else None
    if key and (c is None or not info(c)):
        return C.fail("%s isn't part of a comparison." % C.text(key, 20))
    return C.ok(crew={"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])}, pack=Pack.on(t),
                pairs=pairs(t), view=view(t, c) if c is not None else None)
