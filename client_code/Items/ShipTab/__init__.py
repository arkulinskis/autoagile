from anvil import *

from ._anvil_designer import ShipTabTemplate


class ShipTab(ShipTabTemplate):
    """A week to pick on the ship log page. item = {i, text, on, host}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.tab.text = self.item["text"]
        self.tab.role = ["seg", "on"] if self.item["on"] else ["seg"]

    @handle("tab", "click")
    def tab_click(self, **event_args):
        self.item["host"].pick(self.item["i"])
