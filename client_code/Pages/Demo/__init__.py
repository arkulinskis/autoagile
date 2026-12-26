from anvil import *
import anvil.server

from ._anvil_designer import DemoTemplate
from ... import state


class Demo(DemoTemplate):
    """#demo: the made-up crew Nova FM for people without an account. Read-only, and it says so. One call: public_demo (a copy taken when
    the example data was loaded, so nothing anyone types into the sandbox shows here)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.heading(self.title, 1)
        self.guest_cta.visible, self.member_cta.visible = not state.me(), bool(state.me())
        try:
            d = anvil.server.call("public_demo")
        except Exception as e:
            print("public_demo failed: %r" % (e,))
            self._off("We couldn't load the example crew. Reload the page to try again.")
            return
        if not d["ok"]:
            self._off(d["error"])
            return
        self.off_box.visible = False
        c = d["crew"]
        self.sub.text = "%s, with %s" % (c["mission"].rstrip("."), state.plural(c["agents"], "AI agent"))
        self.pipe.draw(d["flow"], agents=c["agents"], link=False)
        self.say.text = d["flow"]["diagnosis"]["head"] + ". " + d["flow"]["diagnosis"]["text"]
        self.todo_panel.items = [dict(x, still=True) for x in d["decisions"]]
        self.receipts_panel.items = d["receipts"]
        v = d["compare"]
        self.compare_box.visible = bool(v)
        if v:
            self.pair_title.text = v["title"]
            state.heading(self.pair_title, 3)
            self.head_a.text, self.head_b.text = [s["agent"]["name"] for s in v["sides"]]
            self.rows_panel.items = v["rows"]
        self.lanes_panel.items = d["lanes"]

    def _off(self, why):
        self.page.visible = False
        self.off_text.text = why
