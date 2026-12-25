"""The Crew Pack: one payment per crew (price and lists in lifetime_config.py), on top of the shared Lifetime.py checkout.

Lifetime.py sells to a person; a pack belongs to a CREW, so everyone in it has the paid parts. pack_checkout() makes the Stripe
session and remembers which crew it was for (app_settings "pack:<team id>" = session ids, "pack_session:<id>" = team id).
Lifetime.py records the payment as usual (return address or webhook), and on(t) looks the crew's sessions up in
lifetime_purchases. Access an admin gives by email (Admin, Lifetime sales) covers every crew that person owns.
Demo crews always have everything, so people can try it first. No Stripe key = everything is free, as before.

    from . import Pack
    if not Pack.on(t): return Pack.locked("Merged pull requests approve cards")
"""
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as M
from . import Lifetime


def on(t):
    s = Lifetime.settings()
    if not Lifetime.gate_on(s) or t["is_demo"]:
        return True
    for sid in C.get_setting("pack:" + t.get_id()) or []:
        if Lifetime._active(app_tables.lifetime_purchases.get(session=sid), s):
            return True
    owner = t["owner"]
    if owner is None:
        return False
    if C.is_admin(owner):
        return True
    return any(Lifetime._active(r, s) for r in app_tables.lifetime_purchases.search(user=owner)
               if not r["session"] or not C.get_setting("pack_session:" + r["session"]))


def locked(feature):
    return dict(C.fail("%s is part of the Crew Pack ($%s once per crew)." % (feature, Lifetime.settings()["price"])), pack=True)


@anvil.server.callable(require_user=True)
def pack_status(team_id):
    t, me, role = M.access(team_id)
    s = Lifetime.settings()
    gate = Lifetime.gate_on(s)
    return {"gate": gate, "on": on(t), "price": s["price"], "crew": t["name"], "demo": bool(t["is_demo"]), "paid": list(Lifetime.cfg("PAID", [])),
            "free": list(Lifetime.cfg("FREE", [])), "test_mode": gate and Lifetime.test_mode()}


@anvil.server.callable(require_user=True)
def pack_checkout(team_id):
    """{url}: the Stripe Checkout page for this crew's pack. Any member may pay for the crew."""
    t, me, role = M.access(team_id)
    s = Lifetime.settings()
    if not Lifetime.gate_on(s):
        return C.fail("Everything is free right now, so there is nothing to buy.")
    if t["is_demo"]:
        return C.fail("Demo crews already have everything. Start your own crew first.")
    if on(t):
        return C.fail("%s already has the Crew Pack." % t["name"])
    origin = (anvil.server.get_app_origin() or "").rstrip("/")
    ref = Lifetime.user_ref(me)
    fields = [("mode", "payment"), ("success_url", origin + "/#lifetime/{CHECKOUT_SESSION_ID}"), ("cancel_url", origin + "/#lifetime-cancelled"),
              ("client_reference_id", ref), ("customer_email", me["email"] or ""), ("payment_method_types[0]", "card"),
              ("line_items[0][quantity]", "1"), ("line_items[0][price_data][currency]", s["currency"]),
              ("line_items[0][price_data][unit_amount]", str(int(round(float(s["price"]) * 100)))),
              ("line_items[0][price_data][product_data][name]", "AutoAgile Crew Pack for %s" % t["name"]),
              ("line_items[0][price_data][product_data][description]", "One payment for one crew. No subscription."),
              ("payment_intent_data[capture_method]", s["capture"]), ("payment_intent_data[description]", "AutoAgile Crew Pack (%s)" % t["key"]),
              ("payment_intent_data[metadata][lifetime]", "1"), ("payment_intent_data[metadata][user]", ref), ("metadata[lifetime]", "1"),
              ("allow_promotion_codes", "true")]
    try:
        r = Lifetime._stripe("checkout/sessions", fields)
    except Exception as e:
        print("Crew Pack checkout failed: %r" % (e,))
        return C.fail("We couldn't reach the payment page. Please try again in a minute.")
    url, sid = str(r.get("url") or ""), str(r.get("id") or "")
    if not url.startswith("https://") or not re.fullmatch(r"cs_(live|test)_\w+", sid):
        return C.fail("We couldn't reach the payment page.")
    mine = C.get_setting("pack:" + t.get_id()) or []
    kept = [x for x in mine[:-20] if app_tables.lifetime_purchases.get(session=x) is not None]   # old tries nobody paid are dropped
    C.set_setting("pack:" + t.get_id(), kept + mine[-20:] + [sid])
    C.set_setting("pack_session:" + sid, t.get_id())
    return C.ok(url=url)
