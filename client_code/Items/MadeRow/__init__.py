from anvil import *

from ._anvil_designer import MadeRowTemplate
from ... import state


class MadeRow(MadeRowTemplate):
    """A card made from Prepsto feedback. item = a row of get_prepsto()["made"] + can_close. Raises x-close(row) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        state.set_attr(self.link, "href", "#card/" + x["key"])
        self.key.text, self.title.text = x["key"], x["title"]
        self.facts.text = ("Closed in Prepsto %s by %s." % (state.ago(x["closed"]), x["closed_by"]) if x["closed"] else
                           "Shipped %s. The feedback is still open in Prepsto." % state.ago(x["when"]) if x["done"] else "%s. The feedback stays open until this ships." % x["status"])
        self.shut.visible = x["done"] and not x["closed"] and x["can_close"]
        state.set_control_attr(self.shut, "aria-label", "Close the feedback behind " + x["key"])

    @handle("shut", "click")
    def shut_click(self, **event_args):
        self.parent.raise_event("x-close", row=self.item)
