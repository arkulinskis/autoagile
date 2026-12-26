from anvil import *

from ._anvil_designer import DecisionRowTemplate
from ... import state


class DecisionRow(DecisionRowTemplate):
    """Something only a person can settle. item = {kind, title, text, go, do} from Morning.decisions, + still (no link, for the public demo)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        d = self.item
        state.heading(self.title, 3)
        self.link.visible = not d.get("still")
        state.set_attr(self.link, "href", "#" + d["go"])
