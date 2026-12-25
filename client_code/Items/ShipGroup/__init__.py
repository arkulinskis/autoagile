from anvil import *

from ._anvil_designer import ShipGroupTemplate


class ShipGroup(ShipGroupTemplate):
    """New, Fixed or Under the hood, with its lines. item = {name, text}."""

    def __init__(self, **properties):
        super().__init__(**properties)
