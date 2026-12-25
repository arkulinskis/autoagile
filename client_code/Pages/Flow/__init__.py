from anvil import *

import math
from datetime import date, timedelta

from ._anvil_designer import FlowTemplate
from ... import aa, pack, state

BRAKE = {"holding": "Holding now: Review is full, so agents are told to finish what they have. People can still move any card.",
         "on": "On. Agents get new cards as long as Review is under its limit.",
         "off": "Off. Agents keep taking new cards even when nobody has time to review them."}


class Flow(FlowTemplate):
    """#flow: the pipeline in 3D with a time slider, one plain diagnosis, the numbers per stage, the review brake, the wait
    per review size, a look two weeks ahead at the review pile (plain arithmetic, no guess about people), and agents that
    stopped calling. One call: get_flow."""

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
        self._ahead(f["stages"])
        self.quiet_box.visible = bool(quiet)
        self.quiet_panel.items = quiet

    # ----------------------------------------------------------------------------- two weeks ahead
    def _ahead(self, stages):
        by = {s["id"]: s for s in stages}
        self.pile, self.limit = by["review"]["n"], by["review"]["limit"]
        self.comes, self.goes = by["doing"]["rate"], by["review"]["rate"]   # hand-ins and approvals a day
        self.ahead_box.visible = bool(self.pile or self.comes)
        need = self.comes + max(0, self.pile - self.limit) / 7.0
        self.need = max(0.5, math.ceil(need * 2 - 0.001) / 2.0)
        self.pick = self.need
        self.ahead_text.text = "%s in Review, limit %d. Over the last two weeks %.1f a day were handed in and %.1f a day approved." % (
            state.plural(self.pile, "card"), self.limit, self.comes, self.goes)
        state.live(self.ahead_result)
        self._ahead_draw()

    def _ahead_line(self, rate):
        return [round(max(0, self.pile + (self.comes - rate) * d), 1) for d in range(15)]

    def _ahead_draw(self):
        now, then = self._ahead_line(self.goes), self._ahead_line(self.pick)
        self.per_day.text = "%g a day" % self.pick
        self.less.enabled = self.pick > 0.5
        self.more.enabled = self.pick < 30
        ok = next((d for d, n in enumerate(then) if n <= self.limit), None)
        if ok is None:
            t = "With %g approvals a day, Review is still over its limit in two weeks." % self.pick
        elif then[-1] > self.limit:
            t = "With %g approvals a day, Review goes over its limit within two weeks." % self.pick
        elif ok == 0:
            t = "With %g approvals a day, Review stays under its limit." % self.pick
        else:
            t = "With %g approvals a day, Review is back at its limit in about %s." % (self.pick, state.plural(ok, "day"))
        if self.pick != self.need:
            t += " %g a day would do it within a week." % self.need if self.pile > self.limit else " %g a day keeps up." % self.need
        self.ahead_result.text = t + " This assumes hand-ins keep their pace."
        days = [date.today() + timedelta(days=d) for d in range(15)]
        names = [state.short_date(d.isoformat()) for d in days]
        self.ahead_chart.draw("lines", {"height": 230, "title": "Cards in Review, two weeks ahead", "x": names,
                                        "series": [{"name": "Limit", "color": "var(--c-warn)", "values": [self.limit] * 15, "dashed": True},
                                                   {"name": "At today's pace", "color": "var(--c-faint)", "values": now},
                                                   {"name": "With %g a day" % self.pick, "color": "var(--ch-1)", "values": then, "area": True}]},
                              ["Day", "At today's pace", "With %g a day" % self.pick], [[names[i], now[i], then[i]] for i in range(15)])

    @handle("less", "click")
    def less_click(self, **event_args):
        self.pick = max(0.5, self.pick - 0.5)
        self._ahead_draw()

    @handle("more", "click")
    def more_click(self, **event_args):
        self.pick = min(30, self.pick + 0.5)
        self._ahead_draw()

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
