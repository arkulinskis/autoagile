from anvil import *

from ._anvil_designer import ReceiptLineTemplate

SOURCE = {"agent": "reported by the agent", "github": "confirmed by GitHub", "board": "recorded by AutoAgile"}


class ReceiptLine(ReceiptLineTemplate):
    """One line of a work receipt and where it came from. item = {label, text, source, warn} (Receipts.lines on the server)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        x = self.item
        self.classes["again"] = bool(x.get("again"))   # the label stays for screen readers
        self.classes["none"] = x["source"] == "none"
        self.source.visible = x["source"] in SOURCE
        self.source.text = SOURCE.get(x["source"], "")
        self.source.role = ["wr-src", "wr-" + x["source"]]
        self.warn.visible = bool(x.get("warn"))
        self.warn.text = x.get("warn") or ""
