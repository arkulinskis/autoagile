from anvil import *

import datetime

from ._anvil_designer import MorningTemplate
from ... import aa, state


class Morning(MorningTemplate):
    """#morning: what agents did while you were away. Decisions first (three, the rest on request), then what was handed in with its
    receipts, what was finished, where it got stuck and what it cost. Nothing is sent by email. One call: get_morning."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.span, self.all = "visit", False
        self._load()

    def _since(self):
        """The start as UTC. Last night = yesterday 18:00 on this computer's clock."""
        now = datetime.datetime.now().astimezone()
        if self.span == "visit":
            return None
        if self.span == "night":
            start = (now - datetime.timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
        else:
            start = now - datetime.timedelta(days=1 if self.span == "day" else 7)
        return start.astimezone(datetime.timezone.utc).isoformat()

    def _load(self):
        d = state.call("get_morning", self.crew["id"], self._since())
        if not d:
            return
        self.d = d
        self.demo_note.visible = d["crew"]["demo"]
        first = d["first"] and self.span == "visit"
        self.sub.text = "%s, since %s%s" % (d["crew"]["name"], state.date_time(d["since"]), " (your first visit here, so the last 24 hours)" if first else "")
        for k, b in (("visit", self.s_visit), ("night", self.s_night), ("day", self.s_day), ("week", self.s_week)):
            b.role = ["seg", "on"] if k == self.span else ["seg"]
            state.set_control_attr(b, "aria-pressed", "true" if k == self.span else "false")
        self._decisions()
        self.hand_title.text = "Handed in (%d)" % len(d["handed"])
        self.hand_panel.items = d["handed"]
        self.hand_empty.visible = not d["handed"]
        self.done_title.text = "Finished (%d)" % len(d["done"])
        self.done_panel.items = d["done"]
        self.done_empty.visible = not d["done"]
        self.stuck_panel.items = [{"text": x["title"], "sub": x["text"], "go": x["go"], "cls": "warn"} for x in d["stuck"]]
        self.stuck_empty.visible = not d["stuck"]
        self.spent_panel.items = d["spent"]
        self.spent_empty.visible = not d["spent"]
        for x in (self.hand_title, self.done_title):
            state.heading(x, 2)

    def _decisions(self):
        todo = self.d["decisions"]
        self.todo_panel.items = todo if self.all else todo[:3]
        self.todo_empty.visible = not todo
        self.more.visible = len(todo) > 3 and not self.all
        self.more.text = "Show %d more" % (len(todo) - 3)

    def _pick(self, span):
        self.span = span
        self._load()

    @handle("more", "click")
    def more_click(self, **event_args):
        self.all = True
        self._decisions()

    @handle("s_visit", "click")
    def s_visit_click(self, **event_args):
        self._pick("visit")

    @handle("s_night", "click")
    def s_night_click(self, **event_args):
        self._pick("night")

    @handle("s_day", "click")
    def s_day_click(self, **event_args):
        self._pick("day")

    @handle("s_week", "click")
    def s_week_click(self, **event_args):
        self._pick("week")
