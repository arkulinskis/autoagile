"""The agent work receipt: what a finished agent task changed, how it was tested, what it cost and who reviewed it.

One row in `receipts` per hand-in. Every line says where it came from:
  agent   "reported by the agent": what it sent with submit and log. Not checked by anyone
  github  "confirmed by GitHub": from signed webhook deliveries (GitHub.py keeps them in cards.pulls)
  board   "recorded by AutoAgile": the hand-in time and the person who approved it here
  none    nobody told us. The line says "not reported"; nothing is ever guessed

Agents write `reported` once, when they hand in. There is no operation that lets an agent name a reviewer or change a receipt later.
Cards.apply_move calls moved(), which closes the receipt when a person approves, sends back or takes the work out of Review; from then on it is
a finished record with its own copy of what GitHub had confirmed. A new hand-in makes a new receipt.
"""
import datetime as dt

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Paths
from . import Trust

MAX_FILES = 300
OUTCOME = {"waiting": "Waiting for a person", "approved": "Approved", "sent_back": "Sent back", "not_picked": "Not picked", "withdrawn": "Taken out of review"}


# ------------------------------------------------------------------------------------------- what the agent sends
def _count(v, name):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v or not 0 <= v <= 1000000:
        raise ValueError("%s is a whole number, 0 or more." % name)
    return int(v)


def clean_report(data):
    """The optional receipt fields of submit. Raises ValueError with a reason the agent can act on."""
    out = {}
    if data.get("files") is not None:
        out["files"] = Paths.clean(data["files"], MAX_FILES)
    tests = data.get("tests")
    if tests is not None:
        if not isinstance(tests, dict):
            raise ValueError("tests is an object: {\"command\", \"passed\", \"failed\", \"skipped\"}. Put words in \"tested\".")
        x = {k: _count(tests.get(k), "tests." + k) for k in ("passed", "failed", "skipped")}
        x["command"] = C.text(tests.get("command"), 200)
        if any(v not in (None, "") for v in x.values()):
            out["tests"] = x
    if C.text(data.get("tested"), 500):
        out["tested"] = C.text(data.get("tested"), 500, multiline=True)
    if data.get("cost_usd") is not None:
        out["cost_usd"] = Trust.clean_money(data["cost_usd"])
    if C.text(data.get("model"), 60):
        out["model"] = C.text(data.get("model"), 60)
    return out


def handed_in(t, c, a, report):
    """A new receipt for this hand-in. The cost is the agent's total on this card, from log or from submit."""
    for r in app_tables.receipts.search(card=c, outcome="waiting"):
        r.update(outcome="withdrawn", closed_at=C.now())
    spent = (Trust.guard(c).get("spent") or {}).get(a.get_id())
    if spent is not None:
        report = dict(report, cost_usd=spent["usd"])
    return app_tables.receipts.add_row(team=t, card=c, agent=a, agent_name=a["name"], created=C.now(), reported=report, github=None, reviewer=None,
                                       outcome="waiting", closed_at=None, is_demo=bool(t["is_demo"]))


def moved(c, old, new, user=None, reviewer=None, outcome=None):
    """A card left Review (or was approved from elsewhere): close its open receipt with who decided."""
    if new == "review":
        return
    for r in app_tables.receipts.search(card=c, outcome="waiting"):
        who = reviewer or ({"name": C.name_of(user), "how": "here"} if user is not None else None)
        r.update(outcome=outcome or ("approved" if new == "done" else "withdrawn"), closed_at=C.now(), github=confirmed(c), reviewer=who)


# ------------------------------------------------------------------------------------------- what GitHub confirmed
def confirmed(c):
    """What signed deliveries said about this card's pull requests, or None. Checks count only for the newest commit we know of."""
    pulls = [p for p in c["pulls"] or [] if p.get("n") or p.get("files")]
    if not pulls:
        return None
    out = {"pulls": [], "files": [], "files_n": None, "added": None, "removed": None, "checks": [], "reviews": [], "merged_by": None}
    counted = [p for p in pulls if p.get("files_n") is not None]
    if counted:
        for k in ("files_n", "added", "removed"):
            out[k] = sum(p.get(k) or 0 for p in counted)
    for p in pulls:
        if p.get("n"):
            out["pulls"].append({"n": p["n"], "repo": (p.get("repo") or "").split("/")[-1], "url": p.get("url") or "", "state": p.get("state") or "open"})
        out["files"] += [f for f in p.get("files") or [] if f not in out["files"]]
        out["checks"] += [{"name": k, "result": x["result"]} for k, x in sorted((p.get("checks") or {}).items()) if p.get("sha") and x.get("sha") == p["sha"]]
        out["reviews"] += [{"name": k, "state": v} for k, v in sorted((p.get("reviews") or {}).items())]
        if p.get("state") == "merged" and p.get("merged_by"):
            out["merged_by"] = p["merged_by"]
    out["files"] = out["files"][:MAX_FILES]
    return out


# ------------------------------------------------------------------------------------------- the lines
def _s(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def tests_text(x):
    parts = ["%d %s" % (x[k], k) for k in ("passed", "failed", "skipped") if x.get(k) is not None]
    text = ", ".join(parts) or "Ran, no counts given"
    return text + (" (%s)" % x["command"] if x.get("command") else "")


def _checks(gh):
    bad = [x["name"] for x in gh["checks"] if x["result"] not in ("success", "neutral", "skipped")]
    if bad:
        return "Checks failed: %s" % ", ".join(bad), False
    return ("Checks passed (%d of %d)" % (len(gh["checks"]), len(gh["checks"])), True) if gh["checks"] else (None, None)


def lines(rep, gh, reviewer, outcome):
    """[{id, label, text, source, warn}] in reading order. Two sources for one thing give two lines, and a warning when they disagree."""
    rep, gh, out = rep or {}, gh or None, []

    def add(lid, label, text, source, warn=""):
        out.append({"id": lid, "label": label, "text": text, "source": source, "warn": warn})
    files = rep.get("files")
    if files is not None:
        add("files", "Files changed", _s(len(files), "file"), "agent")
    if gh and gh.get("files_n") is not None:
        size = "" if gh.get("added") is None else ", +%d and -%d lines" % (gh["added"], gh["removed"] or 0)
        warn = "The agent named %s, GitHub counts %d." % (_s(len(files), "file"), gh["files_n"]) if files is not None and len(files) != gh["files_n"] else ""
        add("files", "Files changed", _s(gh["files_n"], "file") + size, "github", warn)
    elif gh and gh.get("files"):
        add("files", "Files changed", _s(len(gh["files"]), "file") + " in the pushes we saw", "github")
    if not [x for x in out if x["id"] == "files"]:
        add("files", "Files changed", "Not reported", "none")
    tests = rep.get("tests")
    if tests:
        add("tests", "Tests", tests_text(tests), "agent", "The agent handed in with failing tests." if tests.get("failed") else "")
    elif rep.get("tested"):
        add("tests", "Tests", "In its own words: " + rep["tested"], "agent")
    text, good = _checks(gh) if gh else (None, None)
    if text:
        warn = "The agent reported no failing tests, but checks failed on GitHub." if good is False and tests and not tests.get("failed") else ""
        add("tests", "Tests", text, "github", warn)
    if not [x for x in out if x["id"] == "tests"]:
        add("tests", "Tests", "Not reported", "none")
    cost = rep.get("cost_usd")
    model = rep.get("model")
    if cost is None:
        add("cost", "Cost", "Not reported", "none")
    else:
        add("cost", "Cost", Trust.money(cost) + (" with %s" % model if model else ""), "agent")
    for r in (gh or {}).get("reviews") or []:
        add("review", "Reviewed by", "%s %s" % (r["name"], "approved the pull request" if r["state"] == "approved" else "asked for changes"), "github")
    if reviewer and reviewer.get("how") == "github":
        add("review", "Reviewed by", "%s merged the pull request" % reviewer["name"], "github")
    elif reviewer:
        verb = {"approved": "approved it", "sent_back": "sent it back", "not_picked": "picked the other attempt", "withdrawn": "took it out of review"}[outcome]
        add("review", "Reviewed by", "%s %s" % (reviewer["name"], verb), "board")
    elif not [x for x in out if x["id"] == "review"]:
        add("review", "Reviewed by", "Nobody yet" if outcome == "waiting" else "Not recorded", "none")
    return out


def receipt_dict(r):
    c = r["card"]
    live = r["outcome"] == "waiting"
    gh = confirmed(c) if live else r["github"]
    rep = r["reported"] or {}
    said, seen = rep.get("files") or [], (gh or {}).get("files") or []
    files = [{"path": f, "by": "both" if f in seen else "agent"} for f in said] + [{"path": f, "by": "github"} for f in seen if f not in said]
    return {"id": r.get_id(), "agent": r["agent_name"] or "An agent", "color": r["agent"]["color"] if r["agent"] is not None else None, "created": C.iso(r["created"]),
            "closed_at": C.iso(r["closed_at"]), "outcome": r["outcome"], "outcome_text": OUTCOME.get(r["outcome"], r["outcome"]),
            "lines": lines(rep, gh, r["reviewer"], r["outcome"]), "files": files[:MAX_FILES], "pulls": (gh or {}).get("pulls") or [],
            "key": M.card_key(c), "cost": rep.get("cost_usd")}


def for_card(c, most=5):
    rows = sorted(app_tables.receipts.search(card=c), key=lambda r: r["created"], reverse=True)
    return [receipt_dict(r) for r in rows[:most]]


def newest(c):
    rows = for_card(c, 1)
    return rows[0] if rows else None


def forget_agent(a):
    for r in app_tables.receipts.search(agent=a):
        r["agent"] = None   # the name stays on the receipt


# ------------------------------------------------------------------------------------------- totals
def stats(t, days=30):
    """Per agent and for the crew: receipts, how many carry a cost, the reported cost, attempts that were not picked.
    A card counts once per agent, with that agent's highest total: a second hand-in repeats what the first one cost."""
    since = C.now() - dt.timedelta(days=days)
    best = {}
    for r in app_tables.receipts.search(team=t):
        if r["created"] is None or r["created"] < since or r["card"] is None:
            continue
        key = (r["agent"].get_id() if r["agent"] is not None else r["agent_name"], r["card"].get_id())
        x = best.setdefault(key, {"cost": None, "lost": False})
        cost = (r["reported"] or {}).get("cost_usd")
        if cost is not None:
            x["cost"] = max(cost, x["cost"] or 0)
        x["lost"] = x["lost"] or r["outcome"] == "not_picked"

    def block(rows):
        costs = [x["cost"] for x in rows if x["cost"] is not None]
        lost = [x for x in rows if x["lost"]]
        return {"n": len(rows), "with_cost": len(costs), "cost": round(sum(costs), 2), "not_picked": len(lost),
                "lost_cost": round(sum(x["cost"] or 0 for x in lost), 2)}
    agents = {}
    for (aid, _), x in best.items():
        agents.setdefault(aid, []).append(x)
    return {"crew": dict(block(list(best.values())), days=days), "agents": {k: block(v) for k, v in agents.items()}}


@anvil.server.callable(require_user=True)
def get_receipts(card_id):
    c, t, me, role = M.card_access(card_id)
    return {"key": M.card_key(c), "receipts": for_card(c)}
