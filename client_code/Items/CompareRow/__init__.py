from anvil import *

from ._anvil_designer import CompareRowTemplate


class CompareRow(CompareRowTemplate):
    """One question, two answers. item = {label, cells: [A, B]} from Compare.table."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.a.text, self.b.text = [c or "The card was deleted" for c in self.item["cells"]]
