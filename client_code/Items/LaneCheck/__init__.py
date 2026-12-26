from anvil import *

from ._anvil_designer import LaneCheckTemplate


class LaneCheck(LaneCheckTemplate):
    """A tick for one board lane. item = {id, text, on}. Raises x-lane(lane_id, on) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.box.text, self.box.checked = self.item["text"], self.item["on"]

    @handle("box", "change")
    def box_change(self, **event_args):
        self.parent.raise_event("x-lane", lane_id=self.item["id"], on=self.box.checked)
