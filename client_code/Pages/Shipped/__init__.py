from anvil import *
import anvil.server

from ._anvil_designer import ShippedTemplate
from ... import aa, state


class Shipped(ShippedTemplate):
    """#shipped/<code>: a crew's public ship log (no sign-in). Only the lines the crew published."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        code = (args[0] if args else "").upper()
        d = anvil.server.call("public_shiplog", code)
        ok = bool(d.get("ok"))
        self.bad_box.visible, self.page.visible = not ok, ok
        if not ok:
            self.bad_text.text = d.get("error") or "This ship log doesn't work."
            return
        self.title.text = "What %s shipped" % d["crew"]["name"]
        state.heading(self.title, 1)
        self.mission.text = d["crew"]["mission"]
        self.mission.visible = bool(d["crew"]["mission"])
        state.set_attr(self.rss_link, "href", aa.api_base() + "/shiplog/" + code)
        self.weeks_panel.items = [dict(w, groups=d["groups"]) for w in d["weeks"]]
