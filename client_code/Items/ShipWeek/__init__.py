from anvil import *

from ._anvil_designer import ShipWeekTemplate
from ... import state


class ShipWeek(ShipWeekTemplate):
    """A published week. item = {week, intro, lines: [{text, group}], groups}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        w = self.item
        self.when.text = "Week of " + state.short_date(w["week"])
        state.heading(self.when, 2)
        self.intro.text = w["intro"]
        self.intro.visible = bool(w["intro"])
        rows = [{"name": g["name"], "text": "\n".join("\u2022 " + x["text"] for x in w["lines"] if x["group"] == g["id"])} for g in w["groups"]]
        self.groups_panel.items = [r for r in rows if r["text"]]
