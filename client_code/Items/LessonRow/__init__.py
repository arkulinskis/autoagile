from anvil import *

from ._anvil_designer import LessonRowTemplate
from ... import state


class LessonRow(LessonRowTemplate):
    """Why a person sent an agent's card back. item = a row from Agents.lessons(). Raises x-rule(reason) on the panel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        i = self.item
        self.who.text = "%s, %s, %s" % (i["key"], i["agent"], state.ago(i["when"]))
        state.set_attr(self.card_link, "href", "#card/" + i["key"])
        state.set_control_attr(self.rule, "aria-label", "Make it a rule: " + i["reason"][:80])

    @handle("rule", "click")
    def rule_click(self, **event_args):
        self.parent.raise_event("x-rule", reason=self.item["reason"])
