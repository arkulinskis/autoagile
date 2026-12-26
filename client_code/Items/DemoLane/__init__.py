from anvil import *

from ._anvil_designer import DemoLaneTemplate
from ... import state


class DemoLane(DemoLaneTemplate):
    """A read-only board column on the public demo. item = {name, n, cards, human}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        self.name.text = "%s (%d)" % (x["name"], x["n"])
        state.heading(self.name, 3)
        self.cards_panel.items = x["cards"]
        more = x["n"] - len(x["cards"])
        self.more.visible = more > 0
        self.more.text = "and %d more" % more
