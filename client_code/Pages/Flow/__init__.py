from anvil import *

from ._anvil_designer import FlowTemplate
from ... import aa, pack, state

BRAKE = {"holding": "Holding now: Review is full, so agents are told to finish what they have. People can still move any card.",
         "on": "On. Agents get new cards as long as Review is under its limit.",
         "off": "Off. Agents keep taking new cards even when nobody has time to review them."}


class Flow(FlowTemplate):
    """#flow: the pipeline in 3D with a time slider, one plain diagnosis, the numbers per stage, the review brake, the wait
    per review size, and agents that stopped calling. One call: get_flow."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.days = 7
        self.quiet_panel.add_event_handler("x-back", self._take_back)
        self._load()

    def _load(self):
        r = state.call("get_flow", self.crew["id"], self.days)
        if not r:
            return
        f, quiet = r["flow"], r["quiet"]
        self.pack_on = r["pack"]
        self.days = f["days"]
        self.sub.text = "%s, last %d days. Press Replay to watch the cards move." % (r["crew"]["name"], f["days"])
        for d, b in ((7, self.d7), (30, self.d30), (60, self.d60)):
            b.role = ["seg", "on"] if d == self.days else ["seg"]
        agents = len([c for c in f["cards"] if c["agent"]])
        self.pipe.draw(f, agents=min(3, max(len(quiet), 2 if agents else 0)), asleep=len(quiet))
        dg = f["diagnosis"]
        self.head.text, self.text.text = dg["head"], dg["text"]
        state.heading(self.head, 2)
        self.say.classes.update({k: dg["level"] == k for k in ("bad", "warn", "good", "info")})
        self.do.text = dg["do"]
        state.set_attr(self.do_link, "href", "#" + dg["go"])
        self.stage_panel.items = f["stages"]
        b = f["brake"]
        self.brake_box.checked = b["on"]
        self.brake_text.text = BRAKE["holding" if b["holding"] else "on" if b["on"] else "off"]
        self.weight_panel.items = [{"text": w["level"].capitalize(), "sub": "%s, %s" % (aa.hours_text(w["wait"]), state.plural(w["n"], "card")) if w["n"] else "no cards yet"}
                                   for w in r["weights"]]
        self.quiet_box.visible = bool(quiet)
        self.quiet_panel.items = quiet

    def _span(self, days):
        if days > 7 and not self.pack_on:
            pack.offer(self.crew["id"], "Going back more than 7 days")
            return
        self.days = days
        self._load()

    @handle("d7", "click")
    def d7_click(self, **event_args):
        self._span(7)

    @handle("d30", "click")
    def d30_click(self, **event_args):
        self._span(30)

    @handle("d60", "click")
    def d60_click(self, **event_args):
        self._span(60)

    @handle("brake_box", "change")
    def brake_box_change(self, **event_args):
        if state.call("set_brake", self.crew["id"], self.brake_box.checked) is not None:
            state.toast("Review brake on" if self.brake_box.checked else "Review brake off", "ok")
        self._load()

    def _take_back(self, card, **event_args):
        if confirm("It goes back to Ready with nobody on it. %s can't log or submit on it any more." % card["agent"], title="Take %s back?" % card["key"],
                   buttons=[("Cancel", False), ("Take it back", True)], role="app-dialog"):
            r = state.call("take_back", card["id"])
            if r:
                state.toast(r["message"], "ok")
            self._load()
