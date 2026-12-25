"""The ship log: what a crew finished each week, written from the board and published by hand.

The draft lists the cards finished that week (features and fixes ticked, chores not). A member edits the lines and presses
Publish: that text is stored as it is, so nothing from a card becomes public by itself. The public page (#shipped/<code>) and
its RSS feed show the published lines only: no keys, names, descriptions or links. Writing and copying the draft is free,
the public page is in the Crew Pack. Kept in app_settings: "ship:<team id>" and "shiplog:<code>".
"""
import datetime as dt
import secrets
from xml.sax.saxutils import escape

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Pack
from . import Standup

GROUPS = [("new", "New"), ("fixed", "Fixed"), ("inside", "Under the hood")]
GROUP_OF = {"story": "new", "bug": "fixed"}
MAX_WEEKS, MAX_LINES = 104, 60


def _state(t):
    return dict({"code": None, "weeks": {}}, **(C.get_setting("ship:" + t.get_id()) or {}))


def monday(d):
    return d - dt.timedelta(days=d.weekday())


def finished(t, week):
    """Cards finished in the week that starts on `week` (a Monday)."""
    end = week + dt.timedelta(days=7)
    rows = [c for c in app_tables.cards.search(team=t, status="done") if c["done_at"] is not None and week <= c["done_at"].date() < end]
    rows.sort(key=lambda c: c["done_at"])
    return rows


def draft(t, week):
    lines = []
    for c in finished(t, week)[:MAX_LINES]:
        g = GROUP_OF.get(c["type"] or "story", "inside")
        lines.append({"key": M.card_key(c), "text": c["title"] or "", "group": g, "on": g != "inside", "agent": c["assignee_agent"] is not None})
    return lines


def forget(t):
    st = _state(t)
    for key in ["ship:" + t.get_id()] + (["shiplog:" + st["code"]] if st["code"] else []):
        row = app_tables.app_settings.get(key=key)
        if row is not None:
            row.delete()


def _view(t):
    st, this = _state(t), monday(M.team_today())
    weeks = []
    for i in range(4):
        w = this - dt.timedelta(days=7 * i)
        weeks.append({"week": w.isoformat(), "lines": draft(t, w), "published": st["weeks"].get(w.isoformat())})
    return {"crew": {"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])}, "weeks": weeks, "code": st["code"],
            "published": len(st["weeks"]), "pack": Pack.on(t), "groups": [{"id": i, "name": n} for i, n in GROUPS]}


@anvil.server.callable(require_user=True)
def get_shiplog(team_id):
    t, me, role = M.access(team_id)
    return _view(t)


def _may_publish(t, me):
    if t["is_demo"] and not C.is_admin(me):
        return C.fail("Demo crews can't publish. Start your own crew to share a ship log.")
    return None if Pack.on(t) else Pack.locked("The public ship log")


@anvil.server.callable(require_user=True)
def publish_week(team_id, week, intro, lines):
    """Store a week as the member wrote it, and switch the public page on if it was off."""
    t, me, role = M.access(team_id)
    no = _may_publish(t, me)
    if no:
        return no
    try:
        w = monday(dt.date.fromisoformat(str(week)))
    except ValueError:
        return C.fail("That isn't a week.")
    if w > M.team_today():
        return C.fail("That week hasn't started yet.")
    known = {M.card_key(c): c for c in finished(t, w)}
    out = []
    for x in (lines if isinstance(lines, list) else [])[:MAX_LINES]:
        if not isinstance(x, dict) or x.get("key") not in known:
            continue
        text = C.text(x.get("text"), 200)
        if text:
            c = known[x["key"]]
            out.append({"text": text, "group": GROUP_OF.get(c["type"] or "story", "inside")})
    if not out:
        return C.fail("Tick at least one line to publish.")
    st = _state(t)
    st["weeks"][w.isoformat()] = {"intro": C.text(intro, 600, multiline=True), "lines": out, "at": C.iso(C.now())}
    for old in sorted(st["weeks"])[:-MAX_WEEKS]:
        del st["weeks"][old]
    if not st["code"]:
        st["code"] = "".join(secrets.choice(Standup.ALPHABET) for _ in range(10))
        C.set_setting("shiplog:" + st["code"], t.get_id())
    C.set_setting("ship:" + t.get_id(), st)
    M.log(t, "crew", "%s published the ship log for the week of %s." % (C.name_of(me), w.isoformat()), user=me)
    return C.ok(log=_view(t))


@anvil.server.callable(require_user=True)
def unpublish_week(team_id, week):
    t, me, role = M.access(team_id)
    st = _state(t)
    if st["weeks"].pop(str(week), None) is None:
        return C.fail("That week isn't published.")
    C.set_setting("ship:" + t.get_id(), st)
    M.log(t, "crew", "%s took the ship log for the week of %s offline." % (C.name_of(me), C.text(week, 10)), user=me)
    return C.ok(log=_view(t))


@anvil.server.callable(require_user=True)
def shiplog_off(team_id):
    """Switch the public page off. The weeks are kept; publishing again makes a new address."""
    t, me, role = M.access(team_id)
    st = _state(t)
    if st["code"]:
        row = app_tables.app_settings.get(key="shiplog:" + st["code"])
        if row is not None:
            row.delete()
        st["code"] = None
        C.set_setting("ship:" + t.get_id(), st)
        M.log(t, "crew", "%s switched the public ship log off." % C.name_of(me), user=me)
    return C.ok(log=_view(t))


def public(code):
    """(team, weeks newest first) for a live address, else (None, [])."""
    code = C.text(code, 20).upper()
    tid = C.get_setting("shiplog:" + code) if code else None
    t = C.row_by_id(app_tables.teams, tid) if tid else None
    st = _state(t) if t is not None else None
    if t is None or st is None or st["code"] != code or not Pack.on(t):
        return None, []
    return t, [dict(st["weeks"][w], week=w) for w in sorted(st["weeks"], reverse=True)]


@anvil.server.callable
def public_shiplog(code):
    """What anyone with the address sees (no sign-in)."""
    if C.rate_limited("shiplog", 60, 60):
        return C.fail("Too many looks in a minute. Try again shortly.")
    t, weeks = public(code)
    if t is None:
        return C.fail("This ship log is switched off or has moved. Ask the crew for the new address.")
    return C.ok(crew={"name": t["name"], "mission": t["mission"] or ""}, weeks=weeks, groups=[{"id": i, "name": n} for i, n in GROUPS])


@anvil.server.http_endpoint("/shiplog/:code", methods=["GET"])
def shiplog_rss(code="", **kw):
    t, weeks = public(code)
    if t is None:
        return anvil.server.HttpResponse(404, "This ship log is switched off.", headers={"Content-Type": "text/plain; charset=utf-8"})
    page = (anvil.server.get_app_origin() or "").rstrip("/") + "/#shipped/" + C.text(code, 20).upper()
    items = []
    for w in weeks[:26]:
        body = "".join("<p>%s</p>" % escape(p) for p in (w["intro"] or "").split("\n") if p)
        for gid, name in GROUPS:
            mine = [x for x in w["lines"] if x["group"] == gid]
            if mine:
                body += "<h3>%s</h3><ul>%s</ul>" % (name, "".join("<li>%s</li>" % escape(x["text"]) for x in mine))
        when = dt.datetime.fromisoformat(w["at"]).strftime("%a, %d %b %Y %H:%M:%S +0000")
        items.append("<item><title>%s</title><link>%s</link><guid isPermaLink=\"false\">%s-%s</guid><pubDate>%s</pubDate><description>%s</description></item>" % (
            escape("Week of " + w["week"]), escape(page), escape(C.text(code, 20).upper()), w["week"], when, escape(body)))
    xml = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>%s</title><link>%s</link><description>%s</description>%s</channel></rss>'
           % (escape("%s ship log" % t["name"]), escape(page), escape("What %s finished each week." % t["name"]), "".join(items)))
    return anvil.server.HttpResponse(200, xml, headers={"Content-Type": "application/rss+xml; charset=utf-8"})
