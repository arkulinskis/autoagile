from anvil import *

from ._anvil_designer import FlowRowTemplate
from ... import aa, state


class FlowRow(FlowRowTemplate):
    """One stage in numbers. item = a stage from Flow.snapshot(): {name, n, limit, blocked, oldest, rate, clear}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        s = self.item
        self.name.text = s["name"]
        self.count.text = "%d of %d" % (s["n"], s["limit"])
        self.bar.style["width"] = "%d%%" % min(100, round(100.0 * s["n"] / s["limit"]))
        self.classes["over"] = s["n"] > s["limit"]
        facts = []
        if s["oldest"] is not None:
            facts.append("oldest " + aa.age_text(s["oldest"]))
        if s["blocked"]:
            facts.append("%d blocked" % s["blocked"])
        facts.append("%s a day" % s["rate"] if s["rate"] else "nothing left it in two weeks")
        if s["clear"] is not None and s["n"]:
            facts.append("clears in about %s" % state.plural(max(1, int(round(s["clear"]))), "day"))
        self.facts.text = ", ".join(facts)
