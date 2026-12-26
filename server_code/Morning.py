"""While you were away (#morning): what the agents finished since your last visit, where they got stuck, and the decisions that wait for you.

A page, not an email: nothing is sent. "Your last visit" is the last time you opened this page (app_settings "morning:<team id>:<user id>");
opening it again within four hours still counts as the same visit, so a reload doesn't empty it. Times go out as UTC and the page shows
them in the reader's own time zone; "last night" is worked out in the browser and sent as a start time.
"""
import datetime as dt
import re

import anvil.server
from anvil import tables
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Compare
from . import Flow
from . import Metrics
from . import Receipts
from . import Trust

SAME_VISIT_HOURS = 4
MAX_DAYS = 30
ASKS = re.compile(r"\?|\bunsure\b|\bnot sure\b|\bstuck\b|\bneed (?:a|your|some)\b", re.I)


@tables.in_transaction
def _visit(t, me):
    """When this person's previous visit was (None the first time), and note this one."""
    key = "morning:%s:%s" % (t.get_id(), me.get_id())
    was, now = C.get_setting(key) or {}, C.now()
    last = dt.datetime.fromisoformat(was["last"]) if was.get("last") else None
    since = was.get("since")
    if last is None or Metrics._hours(last, now) >= SAME_VISIT_HOURS:
        since = was.get("last")
    C.set_setting(key, {"last": C.iso(now), "since": since})
    return dt.datetime.fromisoformat(since) if since else None


def _agent(c):
    return c["assignee_agent"]["name"] if c["assignee_agent"] is not None else None


def decisions(t, cards):
    """What only a person can settle, the most pressing first: [{kind, title, text, go, do}]."""
    out, now = [], C.now()

    def add(rank, kind, title, text, go, do):
        out.append({"rank": rank, "kind": kind, "title": title, "text": text, "go": go, "do": do})
    st = Trust.settings(t)
    talk = {}
    for e in sorted(app_tables.events.search(team=t), key=lambda e: e["created"]):
        if e["card"] is not None and e["kind"] in ("agent_log", "comment", "review"):
            talk[e["card"].get_id()] = e   # the newest word on each card
    quiet = {x["key"]: x for x in Flow.quiet_cards(t, cards)}
    seen = set()
    for c in cards:
        key, who = M.card_key(c), _agent(c)
        a = Compare.undecided(c)
        if a:
            left, right = Compare.pair(t, c)
            both = [x for x in (left, right) if x is not None]
            if a["group"] not in seen and all(x["status"] in ("review", "done") for x in both):
                seen.add(a["group"])
                add(2, "Pick one", "%s: both attempts are in" % M.card_key(both[0]), c["title"], "compare/" + M.card_key(both[0]), "Compare them")
            if c["status"] == "review":
                continue
        if c["status"] == "review":
            hours = Metrics._hours(c["review_at"] or c["moved_at"] or now, now)
            rec = Receipts.newest(c) if who else None
            warn = [x["warn"] for x in (rec or {}).get("lines") or [] if x["warn"]]
            add(3 - min(hours, 200) / 100.0 - (1 if warn else 0), "Approve or send back", "%s by %s" % (key, who or "a person"),
                "%s. Waiting %s.%s" % (c["title"], _wait(hours), " " + warn[0] if warn else ""), "review", "Open the review lane")
        elif c["status"] == "doing":
            b = Trust.budget(t, c, st)
            last = talk.get(c.get_id())
            if b["reached"]:
                add(0.5, "Budget reached", "%s stopped at %s" % (key, Trust.money(b["spent"])), "%s. Raise its budget of %s, or take the work back." % (c["title"], Trust.money(b["cap"])),
                    "card/" + key, "Open the card")
            elif last is not None and last["kind"] == "agent_log" and ASKS.search(last["text"] or ""):
                add(1, "Answer a question", "%s asks on %s" % (last["actor_agent"]["name"] if last["actor_agent"] is not None else "An agent", key), C.text(last["text"], 260), "card/" + key, "Answer on the card")
            elif key in quiet:
                add(4, "Take it back or wait", "%s went quiet on %s" % (quiet[key]["agent"], key), "%s. No call for %s." % (c["title"], _wait(quiet[key]["hours"])), "flow", "See quiet agents")
        if c["blocked"] and c["status"] in ("ready", "doing", "review"):
            add(4.5, "Unblock", "%s is blocked" % key, "%s. %s" % (c["title"], c["blocked_reason"] or "No reason given."), "card/" + key, "Open the card")
    for h in Trust.all_collisions(t, cards)[:5]:
        add(2.5, "Same files", "%s and %s meet" % (h["a"]["key"], h["b"]["key"]), "%s %s." % ("Both are %s's and touch" % h["a"]["who"] if h["a"]["who"] == h["b"]["who"] else "%s and %s both touch" % (h["a"]["who"], h["b"]["who"]), ", ".join(h["files"][:3])),
            "card/" + h["a"]["key"], "Decide who goes first")
    out.sort(key=lambda x: x["rank"])
    return [{k: v for k, v in x.items() if k != "rank"} for x in out]


def _wait(hours):
    return "%d hours" % round(hours) if 1.5 <= hours < 48 else "%d days" % round(hours / 24.0) if hours >= 48 else "about an hour" if hours >= 0.75 else "a few minutes"


def summary(t, since):
    cards = list(app_tables.cards.search(team=t))
    now, handed, done, spent = C.now(), [], [], {}
    for r in sorted(app_tables.receipts.search(team=t), key=lambda r: r["created"], reverse=True):
        if r["created"] is not None and since <= r["created"] and r["card"] is not None:
            d = Receipts.receipt_dict(r)
            handed.append({"key": d["key"], "title": r["card"]["title"], "agent": d["agent"], "when": d["created"], "outcome": d["outcome_text"], "waiting": r["outcome"] == "waiting",
                           "facts": [x for x in d["lines"] if x["id"] != "review" and x["source"] != "none"], "warn": [x["warn"] for x in d["lines"] if x["warn"]]})
    for c in cards:
        if c["status"] == "done" and c["done_at"] is not None and c["done_at"] >= since:
            done.append({"key": M.card_key(c), "text": c["title"], "sub": _agent(c) or (C.name_of(c["assignee_user"]) if c["assignee_user"] is not None else "")})
        for x in (Trust.guard(c).get("spent") or {}).values():
            if dt.datetime.fromisoformat(x["at"]) >= since:
                spent[x["name"]] = spent.get(x["name"], 0) + x["usd"]
    live = [c for c in cards if c["status"] != "done" and c["status"] != "closed"]
    todo = decisions(t, live)
    stuck = [x for x in todo if x["kind"] in ("Budget reached", "Answer a question", "Take it back or wait", "Unblock")]
    logs = [e for e in app_tables.events.search(team=t, kind="agent_log") if e["created"] is not None and e["created"] >= since]
    return {"since": C.iso(since), "now": C.iso(now), "decisions": todo[:20], "handed": handed[:30], "done": done[:30], "stuck": stuck[:20],
            "spent": [{"text": k, "sub": Trust.money(v)} for k, v in sorted(spent.items(), key=lambda x: -x[1])], "notes": len(logs)}


@anvil.server.callable(require_user=True)
def get_morning(team_id, since=None):
    """since: an ISO time, or None for "my last visit"."""
    t, me, role = M.access(team_id)
    last, first, now = _visit(t, me), False, C.now()
    if since:
        try:
            start = dt.datetime.fromisoformat(str(since).replace("Z", "+00:00"))
            start = start if start.tzinfo else start.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            return C.fail("That start time isn't a date.")
    else:
        first = last is None
        start = last or now - dt.timedelta(hours=24)
    start = min(now, max(start, now - dt.timedelta(days=MAX_DAYS)))
    return C.ok(crew={"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])}, first=first, last=C.iso(last) if last else None, **summary(t, start))
