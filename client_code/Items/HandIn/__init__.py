from anvil import *

from ._anvil_designer import HandInTemplate
from ... import state


class HandIn(HandInTemplate):
    """Work an agent handed in while you were away, with the facts of its receipt. item = a row of Morning.summary()["handed"]."""

    def __init__(self, **properties):
        super().__init__(**properties)
        h = self.item
        self.key.text = h["key"]
        self.title.text = h["title"]
        state.set_attr(self.link, "href", "#card/" + h["key"])
        self.who.text = "%s, %s. %s." % (h["agent"], state.date_time(h["when"]), h["outcome"])
        self.facts_panel.items = state.grouped(h["facts"])
        self.none.visible = not h["facts"]
