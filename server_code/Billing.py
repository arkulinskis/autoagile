"""AutoAgile's paid plan, per crew (money round 2, 2026-11-27). Subscriptions.py is the shared kit; this is the app's own.

Free: one crew with up to 5 people (FREE_SEATS) and 2 AI agents (FREE_AGENTS). The crew's OWNER pays for more:
$5 per seat a month (subscriptions_config.py). Members are covered by the owner's plan, so every check here looks at
the crew's owner, not at the person clicking. While the gate is off (no App Secret stripe_secret_key) everything is
allowed, exactly as before. Demo sandbox crews are never locked. Only NEW actions are checked (joining, adding an
agent, a second crew, Jira import, opening Reports); crews, people and agents that already exist keep working.
"""
from . import common as C
from . import Subscriptions

FREE_AGENTS = 2


def gate_on():
    return Subscriptions.gate_on()


def crew_paid(t, me=None):
    """Does this crew have the paid features? (gate off, a demo crew, an admin, or the owner has a plan)."""
    if not Subscriptions.gate_on() or t is None or t["is_demo"]:
        return True
    if me is not None and C.is_admin(me):
        return True
    owner = t["owner"]
    return owner is not None and Subscriptions.active(owner)


def seats_ok(t, n, me=None):
    """May this crew have n people?"""
    if not Subscriptions.gate_on() or t is None or t["is_demo"]:
        return True
    if me is not None and C.is_admin(me):
        return True
    owner = t["owner"]
    return Subscriptions.seats_ok(owner, n) if owner is not None else n <= Subscriptions.cfg("FREE_SEATS", 0)


def locked(t, me, feature):
    """The failure reply. The owner gets the plan offer (state.call opens it on "locked"); others are told who pays."""
    owner = t["owner"] if t is not None else None
    if t is None or owner is None or owner == me:
        return {"ok": False, "error": Subscriptions.LOCKED_MESSAGE, "locked": True, "feature": feature}
    return C.fail("%s is part of the paid plan. Ask the crew's owner, %s, to start one." % (feature, C.name_of(owner)))
