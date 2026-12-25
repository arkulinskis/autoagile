"""Flow: where work piles up, and the review brake.

snapshot(t, days) is the picture behind the 3D pipeline (theme/assets/aa-nd.js) on the Deck and on #flow: every card in
Ready, Doing and Review plus what was finished inside the window, the pace of each stage, and one plain diagnosis.
The past is rebuilt from the dates on the cards (started, review_at, done_at), so nothing extra is stored; a card that was
sent back and handed in again only keeps its latest dates.

The review brake is a switch per crew (off by default). While Review is at its WIP limit, agents get no new card from
`next` and `claim` answers 409, so they can't bury the people who review. It never touches people's own moves.
"""
import datetime as dt

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Gates
from . import Metrics
from . import Pack

PACE_DAYS = 14          # the pace of a stage is measured over the last two weeks
FREE_DAYS, PACK_DAYS = 7, 60
QUIET_HOURS = 4         # an agent that holds a card and hasn't called for this long
STAGES = ["ready", "doing", "review"]


# ------------------------------------------------------------------------------------------- the brake
def limits(t):
    return dict(M.DEFAULT_WIP, **(t["wip"] or {}))


def brake_on(t):
    return bool((C.get_setting("flow:" + t.get_id()) or {}).get("brake"))


def brake_message(t):
    """Why agents get no new work right now, or None when they may start something."""
    if not brake_on(t):
        return None
    n, lim = len(app_tables.cards.search(team=t, status="review")), limits(t)["review"]
    if n < lim:
        return None
    return ("Review is full (%d of %d) and this crew's review brake is on. Don't start new work. Finish what you hold, fix "
            "what was sent back, and ask again later." % (n, lim))


@anvil.server.callable(require_user=True)
def set_brake(team_id, on):
    t, me, role = M.access(team_id)
    C.set_setting("flow:" + t.get_id(), {"brake": bool(on)})
    M.log(t, "crew", "%s switched the review brake %s." % (C.name_of(me), "on" if on else "off"), user=me)
    return C.ok(brake=bool(on))


# ------------------------------------------------------------------------------------------- agents that went quiet
def quiet_cards(t, cards):
    out = []
    for c in cards:
        a = c["assignee_agent"]
        if c["status"] != "doing" or a is None:
            continue
        seen = max([x for x in (a["last_seen"], c["moved_at"]) if x is not None] or [C.now()])
        hours = Metrics._hours(seen, C.now())
        if hours >= QUIET_HOURS:
            out.append({"id": c.get_id(), "key": M.card_key(c), "title": c["title"], "agent": a["name"], "hours": round(hours, 1)})
    out.sort(key=lambda x: -x["hours"])
    return out


@anvil.server.callable(require_user=True)
def take_back(card_id):
    """A person takes a card away from an agent that went quiet: back to Ready, assigned to nobody."""
    from . import Cards
    c, t, me, role = M.card_access(card_id)
    a = c["assignee_agent"]
    if c["status"] != "doing" or a is None:
        return C.fail("%s isn't with an agent in Doing any more. Reload the page." % M.card_key(c))
    name = a["name"]
    c["assignee_agent"] = None
    Cards.apply_move(c, "ready", user=me)
    M.log(t, "edit", "%s took %s back from %s." % (C.name_of(me), M.card_key(c), name), card=c, user=me)
    return C.ok(message="%s is back in Ready." % M.card_key(c))


# ------------------------------------------------------------------------------------------- the picture
def _rate(cards, field, since):
    return len([c for c in cards if c[field] is not None and c[field] >= since]) / float(PACE_DAYS)


def _days(n, one="day"):
    n = int(round(n))
    return "%d %s%s" % (n, one, "" if n == 1 else "s")


def _wait(days):
    return "%dh" % max(1, round(days * 24)) if days < 1 else _days(days)


def diagnose(stages, blocked):
    """One sentence about the worst pile, what to do about it, and the page that does it."""
    by = {s["id"]: s for s in stages}
    flight = by["doing"]["n"] + by["review"]["n"]
    full = [s for s in (by["review"], by["doing"]) if s["n"] >= s["limit"]]
    full.sort(key=lambda s: -(s["n"] / float(s["limit"])))   # stable: Review wins a tie
    if full:
        s = full[0]
        text = "%d card%s against a limit of %d." % (s["n"], "" if s["n"] == 1 else "s", s["limit"])
        if s["oldest"] is not None:
            text += " The oldest has been there for %s." % _wait(s["oldest"])
        if s["clear"] is not None:
            text += " At the pace of the last two weeks it takes about %s to clear." % _days(max(1, s["clear"]))
        elif s["n"]:
            text += " Nothing has left this stage in two weeks."
        if s["id"] == "review":
            return {"stage": "review", "level": "bad" if s["n"] > s["limit"] else "warn", "head": "Work piles up in Review", "text": text,
                    "go": "review", "do": "Clear the review lane"}
        return {"stage": "doing", "level": "bad" if s["n"] > s["limit"] else "warn", "head": "Work piles up in Doing", "text": text,
                "go": "board", "do": "Finish something first"}
    if blocked >= 2 and blocked * 3 >= flight:
        return {"stage": "blocked", "level": "warn", "head": "Blocked cards hold things up", "go": "board", "do": "Open the board",
                "text": "%d cards are blocked while %d are in progress or in review." % (blocked, flight)}
    if not flight and by["ready"]["n"]:
        return {"stage": "ready", "level": "info", "head": "Nothing is moving", "go": "board", "do": "Pull a card",
                "text": "%d card%s wait in Ready and nobody has started one." % (by["ready"]["n"], "" if by["ready"]["n"] == 1 else "s")}
    if not flight:
        return {"stage": None, "level": "info", "head": "The pipeline is empty", "go": "backlog", "do": "Fill Ready from the backlog",
                "text": "Move a few estimated cards to Ready and they show up here."}
    return {"stage": None, "level": "good", "head": "Work is flowing", "go": "board", "do": "Open the board",
            "text": "Doing and Review are both under their limits."}


def snapshot(t, days=FREE_DAYS, cards=None):
    now = C.now()
    days = max(1, min(PACK_DAYS if Pack.on(t) else FREE_DAYS, int(days)))
    start = now - dt.timedelta(days=days)
    cards = list(app_tables.cards.search(team=t)) if cards is None else cards
    lim, pace = limits(t), now - dt.timedelta(days=PACE_DAYS)
    out_rate = {"ready": _rate(cards, "started", pace), "doing": _rate(cards, "review_at", pace), "review": _rate(cards, "done_at", pace)}
    stages = []
    for s in STAGES:
        here = [c for c in cards if c["status"] == s]
        ages = [M.days_since(c["moved_at"]) or 0 for c in here]
        rate = out_rate[s]
        stages.append({"id": s, "name": M.STATUS_LABEL[s], "n": len(here), "limit": max(1, lim[s]), "blocked": len([c for c in here if c["blocked"]]),
                       "oldest": max(ages) if ages else None, "rate": round(rate, 2), "clear": round(len(here) / rate, 1) if rate else None})
    live = sorted([c for c in cards if c["status"] in STAGES], key=lambda c: c["moved_at"] or now)
    done = sorted([c for c in cards if c["status"] == "done" and c["done_at"] is not None and c["done_at"] >= start], key=lambda c: c["done_at"])
    blocked = len([c for c in live if c["blocked"]])

    def item(c):
        g = Gates.review_weight(c["gates"] or {})
        return {"key": M.card_key(c), "title": c["title"] or "", "stage": c["status"], "blocked": bool(c["blocked"]),
                "agent": c["assignee_agent"] is not None, "points": c["points"], "weight": g["level"] if g else None,
                "age": M.days_since(c["moved_at"]), "created": C.iso(c["created"]), "started": C.iso(c["started"]),
                "review_at": C.iso(c["review_at"]), "done_at": C.iso(c["done_at"])}

    items = [item(c) for c in live[:120]] + [item(c) for c in done[-240:]]
    line = []
    for i in range(days, -1, -1):
        at = now - dt.timedelta(days=i)
        n = {"ready": 0, "doing": 0, "review": 0, "done": 0}
        for c in live + done:
            s = stage_at(c, at)
            if s:
                n[s] += 1
        line.append(dict(n, at=C.iso(at)))
    load = [Gates.review_weight(c["gates"] or {}) for c in live if c["status"] == "review"]
    return {"stages": stages, "done": len(done), "days": days, "cards": items, "line": line, "blocked": blocked,
            "diagnosis": diagnose(stages, blocked), "brake": {"on": brake_on(t), "holding": bool(brake_message(t))},
            "load": sum(g["load"] if g else 2 for g in load), "heavy": len([g for g in load if g and g["level"] == "heavy"])}


def stage_at(c, at):
    """The stage a card was in at that moment, from its dates. None = not on the board yet."""
    if c["status"] == "done" and c["done_at"] is not None and c["done_at"] <= at:
        return "done"
    if c["status"] in ("review", "done") and c["review_at"] is not None and c["review_at"] <= at:
        return "review"
    if c["status"] != "ready" and c["started"] is not None and c["started"] <= at:
        return "doing"
    return "ready" if c["created"] is not None and c["created"] <= at else None


def waits_by_weight(cards):
    """How long finished cards of each review weight waited for their approval here (median hours, last 60 days)."""
    since, by = C.now() - dt.timedelta(days=60), {"light": [], "normal": [], "heavy": []}
    for c in cards:
        if c["status"] != "done" or c["done_at"] is None or c["done_at"] < since or c["review_at"] is None:
            continue
        g = Gates.review_weight(c["gates"] or {})
        if g:
            by[g["level"]].append(Metrics._hours(c["review_at"], c["done_at"]))
    return [{"level": k, "n": len(v), "wait": round(Metrics.percentile(v, 0.5), 1) if v else None} for k, v in by.items()]


@anvil.server.callable(require_user=True)
def get_flow(team_id, days=FREE_DAYS):
    t, me, role = M.access(team_id)
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = FREE_DAYS
    cards = list(app_tables.cards.search(team=t))
    return {"crew": {"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])},
            "flow": snapshot(t, days, cards), "quiet": quiet_cards(t, cards), "weights": waits_by_weight(cards),
            "pack": Pack.on(t), "free_days": FREE_DAYS, "pack_days": PACK_DAYS}
