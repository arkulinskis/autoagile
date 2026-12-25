from anvil import *

from ._anvil_designer import QuietRowTemplate
from ... import aa, router, state


class QuietRow(QuietRowTemplate):
    """A card whose agent stopped calling. item = {id, key, title, agent, hours}. Raises x-back(card) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        q = self.item
        state.set_attr(self.link, "href", router.href("card", q["key"]))
        self.title.text = q["key"] + " " + q["title"]
        self.who.text = "%s, silent for %s" % (q["agent"], aa.hours_text(q["hours"]))
        state.set_control_attr(self.back, "aria-label", "Take %s back" % q["key"])

    @handle("back", "click")
    def back_click(self, **event_args):
        self.parent.raise_event("x-back", card=self.item)
