"""Prepsto bridge: feedback a crew collects on prepsto.com becomes a card with one click, and shipping the card offers to close the feedback.

The crew's owner pastes their own Prepsto API key (prepsto.com, Claude & API; it starts with psk_). It is kept in app_settings
"prepsto:<team id>", which only server code reads, and is sent to nobody but Prepsto. Pages get its last four characters.
Nothing happens by itself: a person makes each story and a person confirms each closing. The sender's name and email are not copied.

HTTP API used (Prepsto's own README and ApiRoutes.py): GET /me, GET /links, GET /tickets?status=&link=&limit=, GET /tickets/<id>, POST /tickets/<id>.
"""
import re

import anvil.http
import anvil.server
from anvil import tables
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Cards
from . import Pack
from . import Trust

BASE = "https://prepsto.com/_/api/v1"
FEATURE = "The Prepsto bridge"
STATUSES = {"planned": "Planned (approved)", "reviewing": "Under review", "new": "New", "open": "Everything open"}
TICKET = re.compile(r"^[A-Za-z0-9_-]{1,60}$")


class Refused(Exception):
    pass


def config(t):
    return C.get_setting("prepsto:" + t.get_id()) or None


def _call(key, path, data=None):
    """One call to Prepsto -> its JSON. Raises Refused with a sentence for the page; the key is never part of it."""
    base = C.get_setting("prepsto_base") or BASE   # only the tests set this row; no callable writes it
    headers = {"Authorization": "Bearer " + key}
    try:
        if data is None:
            r = anvil.http.request(base + path, method="GET", json=True, headers=headers, timeout=15)
        else:
            r = anvil.http.request(base + path, method="POST", json=True, data=data, headers=headers, timeout=15)
    except anvil.http.HttpError as e:
        status = getattr(e, "status", None)
        said = {401: "Prepsto doesn't accept this key. It may have been revoked or has expired.", 403: "This key isn't allowed to do that. Make one that may update tickets.",
                404: "Prepsto can't find that ticket any more, or this key can't see it.", 429: "Prepsto asks us to slow down. Try again in a few minutes."}
        print("Prepsto bridge: %s answered %s" % (path.split("?")[0], status))
        raise Refused(said.get(status, "Prepsto didn't answer as expected (%s). Try again later." % (status or "no reply")))
    except Exception as e:
        print("Prepsto bridge: %s failed: %s" % (path.split("?")[0], type(e).__name__))
        raise Refused("We couldn't reach Prepsto. Try again in a minute.")
    if not isinstance(r, dict) or r.get("ok") is not True:
        raise Refused("Prepsto's answer didn't make sense. Try again later.")
    return r


def _view(t, cfg, role):
    return {"on": bool(cfg), "hint": cfg["hint"] if cfg else "", "account": cfg["account"] if cfg else "", "can_close": bool(cfg and cfg["can_close"]),
            "links": cfg["links"] if cfg else [], "owner": role == "owner", "demo": bool(t["is_demo"]), "pack": Pack.on(t)}


def _shipped(t):
    """Cards made from feedback: [{id, key, title, status, ticket, done, closed}] with the shipped, still open ones first."""
    out = []
    for c in app_tables.cards.search(team=t):
        if (c["source"] or "").startswith("prepsto:"):
            p = Trust.guard(c).get("prepsto") or {}
            out.append({"id": c.get_id(), "key": M.card_key(c), "title": c["title"], "status": M.STATUS_LABEL.get(c["status"], c["status"]), "ticket": c["source"][8:],
                        "done": c["status"] == "done", "closed": p.get("closed"), "closed_by": p.get("by"), "when": C.iso(c["done_at"])})
    out.sort(key=lambda x: (x["closed"] is not None, not x["done"], x["key"]))
    return out


@anvil.server.callable(require_user=True)
def get_prepsto(team_id):
    t, me, role = M.access(team_id)
    return {"crew": {"id": t.get_id(), "key": t["key"], "name": t["name"], "demo": bool(t["is_demo"])}, "bridge": _view(t, config(t), role),
            "statuses": [{"id": k, "label": v} for k, v in STATUSES.items()], "made": _shipped(t)[:60]}


@anvil.server.callable(require_user=True)
def prepsto_connect(team_id, key):
    t, me, role = M.access(team_id, owner=True)
    if t["is_demo"]:
        return C.fail("Demo crews can't be connected to Prepsto. Start your own crew first.")
    if not Pack.on(t):
        return Pack.locked(FEATURE)
    key = C.text(key, 200)
    if not re.match(r"^psk_[A-Za-z0-9_-]{10,180}$", key):
        return C.fail("A Prepsto key starts with psk_. Make one on prepsto.com under Claude & API.")
    if C.rate_limited("prepsto_connect", 10, 3600):
        return C.fail("That's a lot of tries. Wait an hour and try again.")
    try:
        who = _call(key, "/me")
    except Refused as e:
        return C.fail(str(e))
    k, user = who.get("key") or {}, who.get("user") or {}
    links = [{"id": C.text(x.get("id"), 60), "name": C.text(x.get("name"), 80)} for x in who.get("links") or [] if isinstance(x, dict)][:50]
    cfg = {"key": key, "hint": key[-4:], "account": C.text(user.get("name"), 60), "can_close": "write" in (k.get("scopes") or []), "links": links}
    C.set_setting("prepsto:" + t.get_id(), cfg)
    M.log(t, "crew", "%s connected Prepsto." % C.name_of(me), user=me)
    return C.ok(bridge=_view(t, cfg, role))


@anvil.server.callable(require_user=True)
def prepsto_disconnect(team_id):
    t, me, role = M.access(team_id, owner=True)
    forget(t)
    M.log(t, "crew", "%s disconnected Prepsto." % C.name_of(me), user=me)
    return C.ok(bridge=_view(t, None, role))


def forget(t):
    row = app_tables.app_settings.get(key="prepsto:" + t.get_id())
    if row is not None:
        row.delete()


def _ready(team_id):
    """(team, me, config) or raises Refused."""
    t, me, role = M.access(team_id)
    cfg = config(t)
    if cfg is None:
        raise Refused("This crew isn't connected to Prepsto.")
    if not Pack.on(t):
        raise Refused(Pack.locked(FEATURE)["error"])
    return t, me, cfg


def _ticket(x):
    link, says = x.get("link") or {}, x.get("insights") or {}
    return {"id": C.text(x.get("id"), 60), "url": C.text(x.get("url"), 300) if str(x.get("url") or "").startswith("https://") else "", "kind": C.text(x.get("kind"), 20),
            "status": C.text(x.get("status"), 20), "message": C.text(x.get("message"), 4000, multiline=True), "link": C.text(link.get("name"), 80),
            "summary": C.text(says.get("summary"), 160), "rating": x.get("rating") if isinstance(x.get("rating"), int) else None, "created": C.text(x.get("created"), 40)}


@anvil.server.callable(require_user=True)
def prepsto_tickets(team_id, status="planned", link=""):
    try:
        t, me, cfg = _ready(team_id)
        if status not in STATUSES:
            return C.fail("Pick one of the lists.")
        if link and link not in [x["id"] for x in cfg["links"]]:
            return C.fail("This key can't see that link.")
        if C.rate_limited("prepsto_tickets", 60, 600):
            return C.fail("Give Prepsto a moment and try again.")
        r = _call(cfg["key"], "/tickets?status=%s&limit=50%s" % (status, "&link=" + link if link else ""))
    except Refused as e:
        return C.fail(str(e))
    have = {x["ticket"]: x["key"] for x in _shipped(t)}
    rows = [dict(_ticket(x), card=have.get(x.get("id"))) for x in r.get("tickets") or [] if isinstance(x, dict) and TICKET.match(str(x.get("id") or ""))]
    return C.ok(tickets=rows[:50], total=r.get("total") if isinstance(r.get("total"), int) else len(rows))


@tables.in_transaction
def _make(team_id, user_id, x):
    t, me = app_tables.teams.get_by_id(team_id), app_tables.users.get_by_id(user_id)
    source = "prepsto:" + x["id"]
    old = list(app_tables.cards.search(team=t, source=source))
    if old:
        return M.card_key(old[0]), False
    first = re.split(r"(?<=[.!?])\s|\n", x["message"])[0]
    title = first if 3 <= len(first) <= 90 else (x["summary"] if 3 <= len(x["summary"]) <= 90 else first[:87].rstrip() + "...")
    body = "Feedback from Prepsto (%s%s):\n\n%s" % (x["kind"] or "message", ", " + x["link"] if x["link"] else "", x["message"])
    c = Cards.new_card(t, title if len(title) >= 3 else "Feedback from Prepsto", user=me, body=body, type="bug" if x["kind"] == "bug" else "story", labels=["feedback"], source=source,
                       links=[{"label": "Prepsto ticket", "url": x["url"]}] if x["url"] else [])
    return M.card_key(c), True


@anvil.server.callable(require_user=True)
def prepsto_story(team_id, ticket_id):
    """One click: the ticket becomes a backlog card. It is read again from Prepsto here; the page's copy isn't trusted."""
    if not isinstance(ticket_id, str) or not TICKET.match(ticket_id):
        return C.fail("That ticket doesn't exist.")
    try:
        t, me, cfg = _ready(team_id)
        r = _call(cfg["key"], "/tickets/" + ticket_id)
    except Refused as e:
        return C.fail(str(e))
    x = _ticket(r.get("ticket") or {})
    if x["id"] != ticket_id or not x["message"]:
        return C.fail("Prepsto's answer didn't make sense. Try again later.")
    key, fresh = _make(t.get_id(), me.get_id(), x)
    return C.ok(key=key, message="%s is in the backlog." % key if fresh else "That feedback already is %s." % key)


@anvil.server.callable(require_user=True)
def prepsto_close(card_id):
    """A person confirmed: mark the feedback Done in Prepsto. The sender sees "Done" on their tracking page if the link allows it."""
    c, t, me, role = M.card_access(card_id)
    if not (c["source"] or "").startswith("prepsto:"):
        return C.fail("%s didn't come from Prepsto." % M.card_key(c))
    if c["status"] != "done":
        return C.fail("%s isn't Done yet, so the feedback stays open." % M.card_key(c))
    if (Trust.guard(c).get("prepsto") or {}).get("closed"):
        return C.fail("That feedback is closed already.")
    try:
        _, _, cfg = _ready(t.get_id())
        if not cfg["can_close"]:
            raise Refused("This key may only read. Make one on Prepsto that may update tickets, then connect it here.")
        _call(cfg["key"], "/tickets/" + c["source"][8:], {"status": "done"})
    except Refused as e:
        return C.fail(str(e))
    _closed(c.get_id(), me.get_id())
    return C.ok(message="The feedback behind %s is Done in Prepsto." % M.card_key(c))


@tables.in_transaction
def _closed(card_id, user_id):
    c, me = app_tables.cards.get_by_id(card_id), app_tables.users.get_by_id(user_id)
    if c is None or me is None:
        return  # deleted in the same moment; Prepsto already has its answer
    Trust.put(c, prepsto={"closed": C.iso(C.now()), "by": C.name_of(me)})
    M.log(c["team"], "edit", "%s closed the feedback in Prepsto." % C.name_of(me), card=c, user=me)
