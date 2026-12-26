"""What the Crew Pack is in AutoAgile (Lifetime.py is the same in every app; Pack.py ties a purchase to one crew).

    APP_NAME   shown on the offer; FREE / PAID the two lists on it; PRICE in US dollars, once per crew
    CAPS       unused here: nothing in the pack costs money per use
"""
APP_NAME = "AutoAgile Crew Pack"
FREE = [
    "The board, sprints, forecasts, reports, requests and exports",
    "AI agents over the HTTP API and MCP, the review lane and the review brake",
    "Work receipts, budgets, the same-files warning, the story quality gate and people-only work",
    "The overnight summary, and forecasts with people and agents apart",
    "Pull requests linked to the cards they name",
    "The pipeline view with the last 7 days, and ship log drafts to copy",
]
PAID = [
    "A merged pull request approves its cards",
    "A public ship log page with an RSS feed",
    "Rewind the pipeline by up to 60 days",
    "One story to two agents, compared side by side",
    "The Prepsto bridge: feedback becomes cards, shipping closes the loop",
]
PRICE = 49
CAPS = {}
FREE_CAPS = {}
