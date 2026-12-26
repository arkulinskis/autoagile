from anvil import *

from ._anvil_designer import GoRowTemplate
from ... import state


class GoRow(GoRowTemplate):
    """A row that opens a page: key, text, a note under it. item = {key, text, sub, go, cls}; go is an address without the #."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        self.classes.update({k: x.get("cls") == k for k in ("bad", "warn", "good")})
        state.set_attr(self.link, "href", "#" + (x.get("go") or "card/" + x["key"]))
        self.key.text = x.get("key") or ""
        self.key.visible = bool(x.get("key"))
        self.sub.text = x.get("sub") or ""
        self.sub.visible = bool(x.get("sub"))
