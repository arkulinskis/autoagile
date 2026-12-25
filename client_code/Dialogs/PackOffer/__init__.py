from anvil import *
from anvil.js import window

from ._anvil_designer import PackOfferTemplate
from ... import state


class PackOffer(PackOfferTemplate):
    """The Crew Pack: price, what it adds, what stays free, and the button to Stripe Checkout."""

    def __init__(self, **properties):
        self.crew_id, s, feature = properties.pop("crew_id"), properties.pop("status"), properties.pop("feature", None)
        super().__init__(**properties)
        self.title.text = "Crew Pack for " + s["crew"]
        state.heading(self.title, 2)
        self.feature_label.visible = bool(feature)
        self.feature_label.text = "%s is part of the Crew Pack." % (feature or "")
        self.price_label.text = "$%s once" % s["price"]
        self.paid_list.text = "\n".join("+ " + x for x in s["paid"])
        self.free_list.text = "\n".join("- " + x for x in s["free"])
        self.test_note.visible = bool(s.get("test_mode"))
        self.buy_button.visible = bool(s["gate"] and not s["on"])
        if not s["gate"]:
            self.note.text = "Everything is free right now."
        elif s["demo"]:
            self.note.text = "Demo crews already have everything, so you can try it there."
        elif s["on"]:
            self.note.text = "This crew has the Crew Pack. Thank you!"

    @handle("buy_button", "click")
    def buy_button_click(self, **event_args):
        self.buy_button.enabled = False
        r = state.call("pack_checkout", self.crew_id)
        if r:
            window.location.href = r["url"]
        else:
            self.buy_button.enabled = True

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
