"""GitHub: pull requests keep the board up to date.

A crew's owner makes a webhook address and a secret here and pastes both into GitHub (Settings, Webhooks, "Pull requests").
Every delivery must carry X-Hub-Signature-256, the HMAC-SHA256 of the exact body with that secret. No signature or a wrong
one is refused before the body is read as JSON.

Which cards: every key of this crew in the pull request's title or branch name, and in its text after "closes", "fixes" or
"resolves" ("Closes NOVA-12, NOVA-14"). All of them, not only the first.
What happens:
  opened, reopened or ready   the pull request's link lands on each card (free)
  merged into the main branch  a card in Review goes to Done, because a person merged it; one still in Doing goes to Review (Crew Pack)
  merged elsewhere, or closed  a line on the card's timeline

Agents get no new powers: a bot's merge never approves anything, and an agent's card isn't approved when the same account
opened and merged the pull request (the owner can allow that for one-person crews). The secret lives in app_settings,
which only server code can read; the page shows it once.
"""
import hashlib
import hmac
import json
import re
import secrets

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Cards
from . import Pack

MAX_BODY = 3 * 1024 * 1024
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+((?:[A-Za-z][A-Za-z0-9]*-\d+(?:\s*(?:,|and|&)\s*)?)+)", re.I)


# ------------------------------------------------------------------------------------------- settings
def config(t):
    return C.get_setting("github:" + t.get_id()) or None


def _save(t, cfg):
    C.set_setting("github:" + t.get_id(), cfg)


def forget(t):
    cfg = config(t)
    for key in (["hook:" + cfg["hook"]] if cfg else []) + ["github:" + t.get_id()]:
        row = app_tables.app_settings.get(key=key)
        if row is not None:
            row.delete()


def _view(t, cfg, role):
    base = None
    try:
        base = anvil.server.get_api_origin()
    except Exception as e:   # the local mock has no address; the page then uses its own
        print("GitHub: no API address: %r" % (e,))
    return {"on": bool(cfg), "path": "/github/" + cfg["hook"] if cfg else "", "base": base, "owner": role == "owner", "demo": bool(t["is_demo"]),
            "self_merge": bool(cfg and cfg.get("self_merge")), "deliveries": (cfg or {}).get("deliveries") or [], "pack": Pack.on(t), "key": t["key"]}


@anvil.server.callable(require_user=True)
def get_github(team_id):
    t, me, role = M.access(team_id)
    return _view(t, config(t), role)


@anvil.server.callable(require_user=True)
def github_connect(team_id):
    """A fresh address and secret (the old ones stop working). The secret is in this reply only."""
    t, me, role = M.access(team_id, owner=True)
    if t["is_demo"]:
        return C.fail("Demo crews can't be connected to GitHub. Start your own crew first.")
    old = config(t) or {}
    forget(t)
    cfg = {"hook": secrets.token_urlsafe(18), "secret": secrets.token_hex(32), "self_merge": bool(old.get("self_merge")), "deliveries": []}
    _save(t, cfg)
    C.set_setting("hook:" + cfg["hook"], t.get_id())
    M.log(t, "crew", "%s made a new GitHub webhook." % C.name_of(me), user=me)
    return C.ok(secret=cfg["secret"], github=_view(t, cfg, role))


@anvil.server.callable(require_user=True)
def github_disconnect(team_id):
    t, me, role = M.access(team_id, owner=True)
    forget(t)
    M.log(t, "crew", "%s disconnected GitHub." % C.name_of(me), user=me)
    return C.ok(github=_view(t, None, role))


@anvil.server.callable(require_user=True)
def github_self_merge(team_id, on):
    t, me, role = M.access(team_id, owner=True)
    cfg = config(t)
    if not cfg:
        return C.fail("Connect GitHub first.")
    cfg = dict(cfg, self_merge=bool(on))
    _save(t, cfg)
    M.log(t, "crew", "%s %s agent work to be approved by a merge from the account that opened the pull request." %
          (C.name_of(me), "allowed" if on else "stopped allowing"), user=me)
    return C.ok(github=_view(t, cfg, role))


# ------------------------------------------------------------------------------------------- a delivery
def signed(raw, header, secret):
    want = "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want.encode("ascii"), str(header or "").strip().encode("utf-8"))


def cards_in(t, pr):
    """The crew's cards a pull request names, in order, each once."""
    prefix = re.compile(r"(?<![A-Za-z0-9])%s-(\d{1,7})(?!\d)" % re.escape(t["key"] or "?"), re.I)
    text = "%s\n%s\n" % (pr.get("title") or "", (pr.get("head") or {}).get("ref") or "")
    text += "\n".join(m.group(1) for m in CLOSING.finditer((pr.get("body") or "")[:20000]))
    out = []
    for n in prefix.findall(text):
        c = app_tables.cards.get(team=t, number=int(n))
        if c is not None and c not in out:
            out.append(c)
    return out[:30]


def _link(c, url, label):
    links = list(c["links"] or [])
    if not url or any(x.get("url") == url for x in links):
        return False
    if len(links) >= 10:
        return False
    c.update(links=Cards.clean_links(links + [{"label": label, "url": url}]), updated=C.now())
    return True


def _merged(t, cfg, c, pr, repo, label, paid):
    """One card of a merged pull request. Returns what happened, for the deliveries list."""
    key, by, author = M.card_key(c), pr.get("merged_by") or {}, pr.get("user") or {}
    who = C.text(by.get("login"), 40) or "someone"

    def note(text):
        M.log(t, "comment", "GitHub: " + text, card=c)
    if c["status"] == "done":
        return "%s was already done" % key
    base, main = (pr.get("base") or {}).get("ref"), repo.get("default_branch")
    if base != main:
        note("%s was merged into %s, not into %s, so the card stays where it is." % (label, C.text(base, 60), C.text(main, 60)))
        return "%s: merged into %s, no move" % (key, C.text(base, 40))
    if not paid:
        note("%s was merged by %s. Approve the card in the review lane." % (label, who))
        return "%s: merge noted" % key
    if by.get("type") != "User":
        note("%s was merged by a bot (%s). A person still has to approve the card." % (label, who))
        return "%s: merged by a bot, still needs a person" % key
    if c["assignee_agent"] is not None and by.get("id") == author.get("id") and not cfg.get("self_merge"):
        note("%s was opened and merged by the same account (%s). It's an agent's card, so a person still has to approve it here." % (label, who))
        moved = c["status"] == "doing" and Cards.apply_move(c, "review", by="GitHub")
        return "%s: same account opened and merged, %s" % (key, "moved to Review" if moved else "still needs a person")
    if c["status"] == "review":
        Cards.apply_move(c, "done", by="GitHub (%s merged %s)" % (who, label))
        return "%s approved" % key
    if c["status"] == "doing":
        Cards.apply_move(c, "review", by="GitHub")
        note("%s was merged by %s before the card was handed in. Check it and approve." % (label, who))
        return "%s moved to Review" % key
    note("%s was merged by %s, but the card is in %s." % (label, who, M.STATUS_LABEL.get(c["status"], c["status"])))
    return "%s: merge noted" % key


def handle(t, cfg, event, data):
    """Act on one verified delivery. Returns (short label, what happened)."""
    if event == "ping":
        return "ping", "GitHub says hello. The connection works."
    if event != "pull_request":
        return event, "Not a pull request, ignored."
    pr, action = data.get("pull_request") or {}, data.get("action")
    repo = data.get("repository") or {}
    label = "PR #%s" % C.text(pr.get("number"), 10)
    if action not in ("opened", "reopened", "ready_for_review", "edited", "closed"):
        return "%s %s" % (label, C.text(action, 30)), "Nothing to do."
    cards = cards_in(t, pr)
    if not cards:
        return "%s %s" % (label, action), "No %s card named in the title, the branch or after \"closes\"." % t["key"]
    url, done, paid = C.text(pr.get("html_url"), 400), [], Pack.on(t)
    for c in cards:
        fresh = _link(c, url, "%s %s" % (C.text(repo.get("name"), 40), label))
        if action != "closed":
            if fresh:
                M.log(t, "comment", "GitHub: %s was linked (%s)." % (label, C.text(pr.get("title"), 120)), card=c)
            done.append("%s %s" % (M.card_key(c), "linked" if fresh else "already linked"))
        elif pr.get("merged"):
            done.append(_merged(t, cfg, c, pr, repo, label, paid))
        else:
            M.log(t, "comment", "GitHub: %s was closed without merging." % label, card=c)
            done.append("%s: closed without merging" % M.card_key(c))
    return "%s %s" % (label, "merged" if action == "closed" and pr.get("merged") else action), "; ".join(done)


def _raw():
    b = anvil.server.request.body
    if b is None:
        return b""
    if hasattr(b, "get_bytes"):
        return getattr(b, "get_bytes")()
    return b.encode("utf-8") if isinstance(b, str) else bytes(b)


@anvil.server.http_endpoint("/github/:hook", methods=["POST"])
def github_hook(hook="", **kw):
    def reply(status, text):
        return anvil.server.HttpResponse(status, json.dumps({"ok": status < 300, "message": text}), headers={"Content-Type": "application/json"})
    headers = {str(k).lower(): v for k, v in (anvil.server.request.headers or {}).items()}
    tid = C.get_setting("hook:" + C.text(hook, 60))
    t = C.row_by_id(app_tables.teams, tid) if tid else None
    cfg = config(t) if t is not None else None
    if t is None or not cfg or cfg.get("hook") != hook:
        return reply(404, "This webhook address is switched off. Make a new one in Crew settings, GitHub.")
    if "json" not in str(headers.get("content-type") or "").lower():
        return reply(415, "Set the webhook's content type to application/json in GitHub.")
    raw = _raw()
    if len(raw) > MAX_BODY:
        return reply(413, "That delivery is too big.")
    if not signed(raw, headers.get("x-hub-signature-256"), cfg["secret"]):
        return reply(401, "The signature is missing or wrong. Paste the secret from Crew settings into the webhook.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError:
        return reply(400, "The body isn't valid JSON.")
    if not isinstance(data, dict):
        return reply(400, "The body isn't a JSON object.")
    did = C.text(headers.get("x-github-delivery"), 60)
    if did and any(x.get("id") == did for x in cfg.get("deliveries") or []):
        return reply(200, "Already handled.")
    label, result = handle(t, cfg, C.text(headers.get("x-github-event"), 40), data)
    entry = {"id": did, "at": C.iso(C.now()), "what": label, "result": result[:400]}
    _save(t, dict(cfg, deliveries=([entry] + (cfg.get("deliveries") or []))[:20]))
    return reply(200, result)
