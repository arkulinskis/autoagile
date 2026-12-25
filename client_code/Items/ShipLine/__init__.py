from anvil import *

from ._anvil_designer import ShipLineTemplate
from ... import state


class ShipLine(ShipLineTemplate):
    """One finished card in the ship log draft. item = {i, key, text, group_name, on, agent, host}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        self.box.checked, self.words.text = x["on"], x["text"]
        self.facts.text = "%s, %s%s" % (x["key"], x["group_name"], ", by an agent" if x["agent"] else "")
        self.classes["off"] = not x["on"]
        state.set_control_attr(self.box, "aria-label", "Include " + x["key"])
        state.set_control_attr(self.words, "aria-label", "Text for " + x["key"])

    @handle("box", "change")
    def box_change(self, **event_args):
        self.classes["off"] = not self.box.checked
        self.item["host"].set_line(self.item["i"], "on", self.box.checked)

    @handle("words", "change")
    def words_change(self, **event_args):
        self.item["host"].set_line(self.item["i"], "text", self.words.text)
