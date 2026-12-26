from anvil import *

from ._anvil_designer import PrepstoTemplate
from ... import aa, pack, state

FEATURE = "The Prepsto bridge"


class Prepsto(PrepstoTemplate):
    """#prepsto: feedback from prepsto.com becomes cards, and shipping a card offers to close the feedback. The owner connects it with
    their own API key (kept on the server; the page only gets its last four characters). Every step is a click by a person."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.tickets_panel.add_event_handler("x-story", self._story)
        self.made_panel.add_event_handler("x-close", self._close)
        for box, label in ((self.key_box, "Prepsto API key"), (self.list_box, "Which feedback"), (self.link_box, "Which feedback link")):
            state.set_control_attr(box, "aria-label", label)
        self._load()

    def _load(self):
        d = state.call("get_prepsto", self.crew["id"])
        if not d:
            return
        self.d = d
        b = d["bridge"]
        self.sub.text = "Feedback in, shipped work out, for %s" % d["crew"]["name"]
        self.connect_box.visible = not b["on"] and b["owner"] and not b["demo"]
        self.on_box.visible = b["on"]
        self.off_note.visible = not b["on"] and (b["demo"] or not b["owner"])
        self.off_note.text = "Demo crews can't be connected. Start your own crew first." if b["demo"] else "Not connected yet. The crew's owner can connect it."
        self.state_text.text = "Connected as %s with the key ending in %s.%s" % (b["account"] or "your account", b["hint"], "" if b["can_close"] else " This key may only read, so closing feedback stays in Prepsto.")
        self.disconnect.visible = b["on"] and b["owner"]
        self.list_box.items = [(s["label"], s["id"]) for s in d["statuses"]]
        self.link_box.visible = len(b["links"]) > 1
        self.link_box.items = [("Every link", "")] + [(x["name"], x["id"]) for x in b["links"]]
        self.made_box.visible = bool(d["made"])
        self.made_panel.items = [dict(x, can_close=b["on"] and b["can_close"]) for x in d["made"]]

    def _fetch(self):
        r = pack.call(self.crew["id"], FEATURE, "prepsto_tickets", self.crew["id"], self.list_box.selected_value, self.link_box.selected_value or "")
        if r:
            self.tickets_panel.items = r["tickets"]
            self.tickets_note.text = "%s of %d" % (len(r["tickets"]), r["total"]) if r["tickets"] else "Nothing in this list."
            self.tickets_note.visible = True

    @handle("fetch", "click")
    def fetch_click(self, **event_args):
        self._fetch()

    @handle("connect", "click")
    def connect_click(self, **event_args):
        r = pack.call(self.crew["id"], FEATURE, "prepsto_connect", self.crew["id"], self.key_box.text or "")
        if r:
            self.key_box.text = ""
            state.toast("Prepsto is connected", "ok")
            self._load()

    @handle("disconnect", "click")
    def disconnect_click(self, **event_args):
        if confirm("The key is deleted here. Cards you made stay. To stop the key for good, revoke it in Prepsto too.", title="Disconnect Prepsto?",
                   buttons=[("Cancel", False), ("Disconnect", True)], role="app-dialog"):
            if state.call("prepsto_disconnect", self.crew["id"]):
                self.tickets_panel.items = []
                self.tickets_note.visible = False
                self._load()

    def _story(self, ticket, **event_args):
        r = pack.call(self.crew["id"], FEATURE, "prepsto_story", self.crew["id"], ticket["id"])
        if r:
            state.toast(r["message"], "ok")
            self._load()
            self._fetch()

    def _close(self, row, **event_args):
        if confirm("The feedback behind %s is marked Done in Prepsto. The person who sent it may see that on their tracking page." % row["key"], title="Close the feedback?",
                   buttons=[("Cancel", False), ("Close it", True)], role="app-dialog"):
            r = pack.call(self.crew["id"], FEATURE, "prepsto_close", row["id"])
            if r:
                state.toast(r["message"], "ok")
            self._load()
