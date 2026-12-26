"""What agents may do in a crew: work only people touch, the story quality gate, budgets, and two people or agents in the same files.

Everything here is enforced where agents come in (Agents.agent_op, so the HTTP API, MCP and the console alike). People are never
blocked by it, with one exception: nobody can hand human-only work to an agent without taking the tag or lane off first.

Settings per crew: app_settings "trust:<team id>" = {quality, tags, budget}. Per card: cards.guard, a simple object
  budget     dollars, a person's cap for this card (else the crew's default, else none)
  spent      {agent id: {name, usd, at}}: what each agent says it has cost so far. Reported by the agent, never measured here
  files      planned files as patterns (Paths.py), told_by = who declared them
  override   {by, at, reason}: a person let this card through the quality gate
  attempt    see Compare.py        prepsto   see Bridge.py
"""
import re

import anvil.server
from anvil import tables
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Gates
from . import Paths
from . import Quality

HUMAN_TAG = "human-only"
MAX_BUDGET = 10000
LIVE = ("doing", "review")


# ------------------------------------------------------------------------------------------- settings
def norm_tag(s):
    return re.sub(r"[\s_]+", "-", C.text(s, 24).lower().strip("# "))


def settings(t):
    s = C.get_setting("trust:" + t.get_id()) or {}
    return {"quality": bool(s.get("quality")), "tags": [HUMAN_TAG] + [x for x in s.get("tags") or [] if x != HUMAN_TAG], "budget": s.get("budget")}


def guard(c):
    return dict(c["guard"] or {})


def put(c, **kw):
    """Change parts of a card's guard; None removes a part. Call it inside a transaction."""
    g = guard(c)
    for k, v in kw.items():
        if v is None:
            g.pop(k, None)
        else:
            g[k] = v
    c["guard"] = g


def lock(t):
    """Changes that read or write several cards of one crew go one at a time: all of them write this row first, so two at the same
    moment can't miss each other and can't lock the same cards in opposite order."""
    t["next_number"] = t["next_number"] or 1   # the crew's own row: it always exists. A row made on first use let the first two pass each other.


# ------------------------------------------------------------------------------------------- human-only
def human_reason(t, c, st=None, cols=None):
    """Why agents may not touch this card, or None."""
    st = st or settings(t)
    for x in c["labels"] or []:
        if norm_tag(x) in st["tags"]:
            return "it is tagged \"%s\"" % x
    if c["status"] == "closed":
        return None
    cols = cols or M.columns_of(t)
    if any(x.get("human") for x in cols) and c["status"] != "backlog":
        here = M.column_of(c, cols)
        for x in cols:
            if x["id"] == here and x.get("human"):
                return "it sits in the lane \"%s\", which is for people only" % x["name"]
    return None


def release_from_agent(t, c, me):
    """Work became human-only while an agent had it: take it away. Handed-in work keeps its name, because a person judges it next."""
    a = c["assignee_agent"]
    if a is None or c["status"] in ("review", "done", "closed") or not human_reason(t, c):
        return False
    c["assignee_agent"] = None
    M.log(t, "edit", "%s made this work for people only, so %s was taken off it." % (C.name_of(me), a["name"]), card=c, user=me)
    return True


# ------------------------------------------------------------------------------------------- budget
def money(v):
    return "$%.2f" % v


def clean_money(v, what="cost_usd"):
    if isinstance(v, bool):
        raise ValueError("%s is a number of US dollars, like 1.25." % what)
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s is a number of US dollars, like 1.25." % what)
    if not 0 <= v <= MAX_BUDGET:   # also refuses nan
        raise ValueError("%s goes from 0 to %d US dollars." % (what, MAX_BUDGET))
    return round(v, 4)


def budget(t, c, st=None):
    """{cap, own, spent, reported, reached, left, by}. spent is the sum of what the agents reported."""
    g, st = guard(c), st or settings(t)
    own = g.get("budget")
    cap = own if own is not None else st["budget"]
    by = sorted((g.get("spent") or {}).values(), key=lambda x: x["at"])
    spent = round(sum(x["usd"] for x in by), 4)
    return {"cap": cap, "own": own, "spent": spent, "reported": bool(by), "reached": cap is not None and bool(by) and spent >= cap,
            "left": None if cap is None else round(max(0, cap - spent), 4), "by": [{"name": x["name"], "usd": x["usd"], "at": x["at"]} for x in by]}


def report_cost(t, c, a, usd):
    """The agent's total so far on this card. Totals only go up, so a repeated or late report can't lower one. Returns a note or None."""
    before = budget(t, c)
    spent, aid = dict(guard(c).get("spent") or {}), a.get_id()
    had = (spent.get(aid) or {}).get("usd")
    if had is not None and usd < had:
        return "You reported %s before; cost_usd is your total on this card so far, so the higher number stays." % money(had)
    spent[aid] = {"name": a["name"], "usd": usd, "at": C.iso(C.now())}
    put(c, spent=spent)
    b = budget(t, c)
    if b["reached"] and not before["reached"]:
        M.log(t, "budget", "%s reached its budget: %s of %s, as reported by the agents." % (M.card_key(c), money(b["spent"]), money(b["cap"])), card=c, agent=a)
    return None


def budget_stop(t, c, st=None):
    b = budget(t, c, st)
    if not b["reached"]:
        return None
    return ("%s has reached its budget (%s of %s, as reported). Stop working on it now: submit what you have, or release it with a note. "
            "A person can raise the budget. AutoAgile can't end your process, so please end the run yourself." % (M.card_key(c), money(b["spent"]), money(b["cap"])))


# ------------------------------------------------------------------------------------------- quality gate
def quality(c):
    return Quality.check({"title": c["title"], "body": c["body"], "type": c["type"], "acceptance": c["acceptance"] or [], "gates": Gates.clean(c["gates"] or {})})


def quality_stop(t, c, st=None):
    """(message, missing rules) when the gate keeps agents off this card, or None."""
    st = st or settings(t)
    if not st["quality"] or guard(c).get("override"):
        return None
    q = quality(c)
    if q["ok"]:
        return None
    missing = [r["label"] for r in q["rules"] if not r["ok"]]
    return ("%s isn't clear enough for an agent yet. Missing: %s. A person can add it, or let the card through with a reason." %
            (M.card_key(c), "; ".join(missing)), missing)


# ------------------------------------------------------------------------------------------- the same files
def files_of(c):
    """{pattern: "planned" | "pushed"} for a card: declared files, plus files GitHub saw pushed to its branches."""
    out = {p: "planned" for p in guard(c).get("files") or []}
    for p in c["pulls"] or []:
        if p.get("state") not in ("closed", "merged"):
            out.update({f: "pushed" for f in p.get("files") or []})
    return out


def _side(c):
    who = M.person(c["assignee_user"], c["assignee_agent"])
    return {"id": c.get_id(), "key": M.card_key(c), "title": c["title"] or "", "who": who["name"] if who else "nobody", "status": c["status"]}


def _group(c):
    return (guard(c).get("attempt") or {}).get("group")


def collisions(t, c, cards=None, files=None):
    """Live cards (Doing, Review) that touch the same files as card c: [{card: {...}, files: [...], by}]. A warning, not a lock."""
    mine = files_of(c) if files is None else {p: "planned" for p in files}
    if not mine:
        return []
    cards = cards if cards is not None else [x for s in LIVE for x in app_tables.cards.search(team=t, status=s)]
    out = []
    for o in cards[:80]:
        if o == c or o["status"] not in LIVE or (_group(c) and _group(c) == _group(o)):   # two attempts at one story are meant to meet
            continue
        theirs = files_of(o)
        hit = Paths.overlaps(list(mine), list(theirs)) if theirs else []
        if hit:
            seen = any(mine.get(f) == "pushed" or theirs.get(f) == "pushed" for f in hit)
            out.append({"card": _side(o), "files": hit, "by": "pushed" if seen else "planned"})
    return out


def all_collisions(t, cards=None):
    """Each pair once: [{a, b, files, by}]."""
    live = [x for x in (cards if cards is not None else app_tables.cards.search(team=t)) if x["status"] in LIVE]
    live = sorted([x for x in live if files_of(x)], key=lambda x: x["number"] or 0)[:60]
    out = []
    for i, c in enumerate(live):
        out += [{"a": _side(c), "b": h["card"], "files": h["files"], "by": h["by"]} for h in collisions(t, c, live[i + 1:])]
    return out


def collision_text(hits):
    return "; ".join("%s (%s, %s) also touches %s" % (h["card"]["key"], h["card"]["who"], M.STATUS_LABEL[h["card"]["status"]], ", ".join(h["files"][:3]))
                     for h in hits[:3])


def declare(t, c, files, who, user=None, agent=None):
    """Save the planned files and note new collisions on both cards' timelines. Call it inside a transaction, after lock(t)."""
    put(c, files=files or None, told_by=who if files else None)
    hits = collisions(t, c)
    warned = guard(c).get("warned") or []
    fresh = [h for h in hits if h["card"]["key"] not in warned]
    if fresh and c["status"] in LIVE:
        M.log(t, "collision", "Same files: %s." % collision_text(fresh), card=c, user=user, agent=agent)
        for h in fresh:
            M.log(t, "collision", "Same files: %s (%s) also touches %s." % (M.card_key(c), who, ", ".join(h["files"][:3])),
                  card=app_tables.cards.get_by_id(h["card"]["id"]))
        put(c, warned=(warned + [h["card"]["key"] for h in fresh])[-20:])
    return hits


# ------------------------------------------------------------------------------------------- pages
def card_view(t, c):
    """What the card page shows about limits."""
    st, g = settings(t), guard(c)
    pulled = sorted(f for f, by in files_of(c).items() if by == "pushed")
    return {"human": human_reason(t, c, st), "budget": budget(t, c, st), "files": g.get("files") or [], "told_by": g.get("told_by") or "", "pulled": pulled[:40],
            "collisions": collisions(t, c) if c["status"] not in ("done", "closed") else [], "quality": dict(quality(c), on=st["quality"], override=g.get("override"))}


@anvil.server.callable(require_user=True)
def get_trust(team_id):
    t, me, role = M.access(team_id)
    st, cols = settings(t), M.columns_of(t)
    cards = [c for c in app_tables.cards.search(team=t) if c["status"] in ("ready", "doing", "review")]
    human = [c for c in cards if human_reason(t, c, st, cols)]
    fails = [c for c in cards if c["status"] == "ready" and c not in human and not guard(c).get("override") and not quality(c)["ok"]]
    over = [c for c in cards if budget(t, c, st)["reached"]]
    return {"crew": {"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])}, "settings": st, "always": HUMAN_TAG,
            "columns": [{"id": x["id"], "name": x["name"], "stage": x["stage"], "human": bool(x.get("human"))} for x in cols if x["stage"] in ("ready", "doing")],
            "rules": Quality.RULES, "human": [_side(c) for c in human[:12]], "vague": [_side(c) for c in fails[:12]], "vague_n": len(fails),
            "over": [dict(_side(c), spent=budget(t, c, st)["spent"], cap=budget(t, c, st)["cap"]) for c in over[:12]], "collisions": all_collisions(t, cards)[:12]}


@anvil.server.callable(require_user=True)
@tables.in_transaction
def save_trust(team_id, fields):
    """Any member, like the house rules; every change is written to the crew's timeline."""
    t, me, role = M.access(team_id)
    if not isinstance(fields, dict):
        return C.fail("Nothing to save.")
    lock(t)
    st, notes = settings(t), []
    if "quality" in fields:
        st["quality"] = bool(fields["quality"])
        notes.append("switched the story quality gate %s" % ("on" if st["quality"] else "off"))
    if "tags" in fields:
        raw = fields["tags"]
        raw = raw.split(",") if isinstance(raw, str) else raw if isinstance(raw, list) else []
        tags = []
        for x in raw:
            x = norm_tag(x)
            if x and x != HUMAN_TAG and x not in tags:
                tags.append(x)
        if len(tags) > 12:
            return C.fail("Up to 12 tags for people-only work.")
        st["tags"] = [HUMAN_TAG] + tags
        notes.append("set the people-only tags to %s" % ", ".join(st["tags"]))
    if "budget" in fields:
        v = fields["budget"]
        try:
            st["budget"] = None if v in (None, "") else clean_money(v, "The budget")
        except ValueError as e:
            return C.fail(str(e))
        if st["budget"] == 0:
            return C.fail("A budget is more than 0. Leave it empty for no cap.")
        notes.append("set the usual budget per card to %s" % (money(st["budget"]) if st["budget"] is not None else "none"))
    if "human_columns" in fields:
        want = fields["human_columns"] if isinstance(fields["human_columns"], list) else []
        cols = M.columns_of(t)
        for x in cols:
            if x["stage"] in ("ready", "doing"):
                x["human"] = x["id"] in want
        for s in ("ready", "doing"):
            if all(x.get("human") for x in cols if x["stage"] == s):
                return C.fail("Agents need one %s lane they may use. To keep them out of everything, pause them on the Agents page." % M.STATUS_LABEL[s])
        t["columns"] = cols
        names = [x["name"] for x in cols if x.get("human")]
        notes.append("set the people-only lanes to %s" % (", ".join(names) if names else "none"))
    if not notes:
        return C.fail("Nothing to save.")
    C.set_setting("trust:" + t.get_id(), {"quality": st["quality"], "tags": st["tags"][1:], "budget": st["budget"]})
    M.log(t, "crew", "%s %s." % (C.name_of(me), " and ".join(notes)), user=me, demo=bool(t["is_demo"]))
    if "tags" in fields or "human_columns" in fields:
        for s in ("backlog", "ready", "doing"):
            for c in app_tables.cards.search(team=t, status=s):
                release_from_agent(t, c, me)
    return C.ok()


@anvil.server.callable(require_user=True)
@tables.in_transaction
def set_card_guard(card_id, fields):
    """fields: budget (number or None), files (text or list), override (a reason, or None to take it back)."""
    c, t, me, role = M.card_access(card_id)
    if not isinstance(fields, dict):
        return C.fail("Nothing to save.")
    hits = None
    if "budget" in fields:
        v = fields["budget"]
        try:
            v = None if v in (None, "") else clean_money(v, "The budget")
        except ValueError as e:
            return C.fail(str(e))
        if v == 0:
            return C.fail("A budget is more than 0. Leave it empty to use the crew's usual one.")
        if v != guard(c).get("budget"):
            put(c, budget=v)
            M.log(t, "budget", "%s set the budget to %s." % (C.name_of(me), money(v) if v is not None else "the crew's usual one"), card=c, user=me)
    if "files" in fields:
        try:
            files = Paths.clean(fields["files"])
        except ValueError as e:
            return C.fail(str(e))
        lock(t)
        hits = declare(t, c, files, C.name_of(me), user=me)
    if "override" in fields:
        if fields["override"] is None:
            put(c, override=None)
            M.log(t, "edit", "%s took back the exception to the quality gate." % C.name_of(me), card=c, user=me)
        else:
            why = C.text(fields["override"], 300)
            if len(why) < 10:
                return C.fail("Say why in a sentence (10 characters or more). The crew sees it on the card.")
            put(c, override={"by": C.name_of(me), "at": C.iso(C.now()), "reason": why})
            M.log(t, "edit", "%s let this card through the quality gate: %s" % (C.name_of(me), why), card=c, user=me)
    return C.ok(guard=card_view(t, c), warning=("Same files: %s." % collision_text(hits)) if hits else None)
