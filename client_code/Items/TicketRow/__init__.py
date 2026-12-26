from anvil import *

from ._anvil_designer import TicketRowTemplate
from ... import state


class TicketRow(TicketRowTemplate):
    """A piece of feedback from Prepsto. item = a row of prepsto_tickets. Raises x-story(ticket) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        self.text.text = x["message"] if len(x["message"]) < 420 else x["message"][:400].rstrip() + "..."
        self.facts.text = ", ".join(v for v in (x["kind"].capitalize(), x["link"], x["status"], state.ago(x["created"]) if x["created"] else "") if v)
        self.make.visible = not x["card"]
        state.set_control_attr(self.make, "aria-label", "Make a story from: " + x["message"][:80])
        self.made.visible = bool(x["card"])
        if x["card"]:
            self.made_text.text = "On the board as " + x["card"]
            state.set_attr(self.made, "href", "#card/" + x["card"])

    @handle("make", "click")
    def make_click(self, **event_args):
        self.parent.raise_event("x-story", ticket=self.item)
