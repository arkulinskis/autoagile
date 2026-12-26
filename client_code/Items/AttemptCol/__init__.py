from anvil import *

from ._anvil_designer import AttemptColTemplate
from ... import state


class AttemptCol(AttemptColTemplate):
    """One of two attempts: the agent, its note, its links, and "Pick this one". item = a side from Compare._side, + still (read only).
    Raises x-pick(side) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        s = self.item
        who = s.get("agent")
        self.who.person = who
        self.name.text = who["name"] if who else "Nobody"
        state.heading(self.name, 2)
        self.key.text = "%s, %s" % (s["key"], s["status_text"])
        state.set_attr(self.key_link, "href", "#card/" + s["key"])
        self.key_link.visible = not s.get("still")
        self.summary.content = s["summary"] or "Not handed in yet."
        self.links_panel.items = [dict(x, i=i) for i, x in enumerate(s["links"])]
        self.links_panel.visible = bool(s["links"]) and not s.get("still")
        self.pick.visible = s["can_pick"] and not s.get("still")
        self.pick.text = "Pick %s's work" % (who["name"] if who else "this")

    @handle("pick", "click")
    def pick_click(self, **event_args):
        self.parent.raise_event("x-pick", side=self.item)
