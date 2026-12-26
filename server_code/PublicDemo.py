"""#demo: the example crew Nova FM for people without an account. Read-only, and labelled as an example on the page.

People who sign in can change the demo crew, so its live rows never go on a public page. DemoData.load() calls keep() once, right after
it wrote its own made-up rows, and public_demo() serves that copy with every date moved along, so "3 hours ago" stays true to the story.
"""
import datetime as dt
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M

KEY = "demo_public"
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


def keep(t):
    from . import Compare, Flow, Morning, Receipts, Trust   # they import DemoData's callers
    cards = list(app_tables.cards.search(team=t))
    lanes = []
    for col in M.columns_of(t):
        here = [c for c in cards if c["status"] == col["stage"] and M.column_of(c, M.columns_of(t)) == col["id"]]
        here.sort(key=lambda c: c["done_at"] or c["moved_at"] or c["created"], reverse=col["stage"] == "done")
        rows = []
        for c in here[:6]:
            who = M.person(c["assignee_user"], c["assignee_agent"])
            rows.append({"key": M.card_key(c), "text": c["title"], "sub": (who["name"] + (" (AI)" if who["kind"] == "agent" else "")) if who else "",
                         "cls": "bad" if c["blocked"] or Trust.budget(t, c)["reached"] else ""})
        lanes.append({"name": col["name"], "n": len([c for c in cards if c["status"] == col["stage"] and M.column_of(c, M.columns_of(t)) == col["id"]]), "human": bool(col.get("human")), "cards": rows})
    rec = [r for r in app_tables.receipts.search(team=t) if not (Trust.guard(r["card"]).get("attempt"))]
    rec.sort(key=lambda r: (len(Receipts.receipt_dict(r)["pulls"]) == 0, r["outcome"] != "approved", r["created"]))
    pair = [c for c in cards if Compare.undecided(c)]
    live = [c for c in cards if c["status"] in ("ready", "doing", "review")]
    C.set_setting(KEY, {"at": C.iso(C.now()), "data": {
        "crew": {"name": t["name"], "key": t["key"], "mission": t["mission"] or "", "agents": len(app_tables.agents.search(team=t))}, "flow": Flow.snapshot(t, 7, cards), "lanes": lanes,
        "receipts": [dict(Receipts.receipt_dict(r), title=r["card"]["title"]) for r in rec[:3]], "compare": Compare.view(t, pair[0]) if pair else None,
        "decisions": Morning.decisions(t, live)[:3]}})


def _shift(x, by):
    if isinstance(x, dict):
        return {k: _shift(v, by) for k, v in x.items()}
    if isinstance(x, list):
        return [_shift(v, by) for v in x]
    if isinstance(x, str) and STAMP.match(x):
        return C.iso(dt.datetime.fromisoformat(x) + by)
    return x


@anvil.server.callable
def public_demo():
    """No sign-in and no arguments: the kept copy, or a plain reason why there is none."""
    if C.rate_limited("public_demo", 60, 60):
        return C.fail("Too many looks in a minute. Try again shortly.")
    from . import DemoData
    DemoData.ensure_loaded()
    kept = C.get_setting(KEY)
    if not kept or DemoData.state() != "loaded":
        return C.fail("The example crew isn't switched on right now.")
    return C.ok(example=True, **_shift(kept["data"], C.now() - dt.datetime.fromisoformat(kept["at"])))
