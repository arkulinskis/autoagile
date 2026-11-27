"""What the paid plan means in THIS app (Subscriptions.py is the same in every app; this file is the app's own).

    APP_NAME, PLAN_NAME   shown on the offer and on Stripe
    PRICE                 monthly price in USD (per seat when PER_SEAT)
    YEARLY                yearly price in USD, or None for monthly only
    TRIAL_DAYS            free trial before the first charge (your review window)
    PER_SEAT              True: the plan is bought per seat (employees, team members)
    FREE_SEATS            seats anyone may use without a plan (Subscriptions.seats_ok)
    MIN_SEATS             smallest seat count on a paid plan
    FREE / PAID           what everyone gets / what the plan adds (short lines for the offer)
    owner_of(user)        optional: who pays for this person (e.g. the workspace or studio owner); default themselves
Written by tools/payments_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "AutoAgile"
PLAN_NAME = "Crew plan"
PRICE = 5            # per seat (person) a month
YEARLY = 50          # per seat a year (two months free)
TRIAL_DAYS = 14
PER_SEAT = True
FREE_SEATS = 5       # a crew of up to 5 people is free (plus 2 AI agents, Billing.FREE_AGENTS)
MIN_SEATS = 6
FREE = [
    "One crew with up to 5 people",
    "2 AI agents",
    "Board, backlog, sprints, roadmap and insights",
]
PAID = [
    "More people in a crew ($5 per seat)",
    "More AI agents (up to 12)",
    "More crews",
    "Reports (burn-up, forecast, flow, cycle time)",
    "Jira import",
]


def owner_of(user):
    """Who pays for this person: themselves if they own a crew, else the owner of the first crew they are in.
    (Server checks with a crew at hand use that crew's owner directly: Billing.crew_paid.)"""
    from anvil.tables import app_tables
    try:
        if any(not t["is_demo"] for t in app_tables.teams.search(owner=user)):
            return user
        for m in app_tables.members.search(user=user):
            t = m["team"]
            if t is not None and not t["is_demo"] and t["owner"] is not None:
                return t["owner"]
    except Exception:
        pass
    return user
