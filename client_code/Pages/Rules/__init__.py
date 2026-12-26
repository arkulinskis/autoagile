from anvil import *

from ._anvil_designer import RulesTemplate
from ... import aa, state


def _row(x, sub=None):
    return {"key": x["key"], "text": x["title"], "sub": sub or "%s, %s" % (x["who"], aa.STATUS.get(x["status"], x["status"]))}


class Rules(RulesTemplate):
    """#rules: what agents may do in this crew. People-only tags and lanes, the story quality gate, the usual budget per card, and who
    is in the same files right now. One call: get_trust; every change is save_trust and shows on the crew's timeline."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.lanes_panel.add_event_handler("x-lane", self._lane)
        for box, label in ((self.tags_box, "More people-only tags"), (self.budget_box, "Usual budget per card in US dollars")):
            state.set_control_attr(box, "aria-label", label)
        self._load()

    def _load(self):
        d = state.call("get_trust", self.crew["id"])
        if not d:
            return
        self.d = d
        s = d["settings"]
        self.sub.text = "%s: the limits every agent meets, whichever way it connects" % d["crew"]["name"]
        self.demo_note.visible = d["crew"]["demo"]
        self.tags_box.text = ", ".join(s["tags"][1:])
        self.lanes_panel.items = [{"id": c["id"], "text": "%s is for people only" % c["name"], "on": c["human"]} for c in d["columns"]]
        self.human_panel.items = [_row(x) for x in d["human"]]
        self.human_empty.visible = not d["human"]
        self.gate_box.checked = s["quality"]
        self.rules_panel.items = [{"text": r} for r in d["rules"]]
        n = d["vague_n"]
        self.vague_text.text = ("Every Ready card passes." if not n else "%s in Ready would be held back%s:" % (state.plural(n, "card"), "" if s["quality"] else " if you switched it on"))
        self.vague_panel.items = [_row(x, "See what is missing on the card") for x in d["vague"]]
        self.budget_box.text = "" if s["budget"] is None else "%.2f" % s["budget"]
        self.over_panel.items = [dict(_row(x, "%s reported, budget %s" % ("$%.2f" % x["spent"], "$%.2f" % x["cap"])), cls="bad") for x in d["over"]]
        self.over_panel.visible = bool(d["over"])
        self.meet_panel.items = [{"key": h["a"]["key"], "text": "and %s" % h["b"]["key"], "cls": "warn",
                                  "sub": "%s %s (%s)" % ("Both are %s's and touch" % h["a"]["who"] if h["a"]["who"] == h["b"]["who"] else "%s and %s both touch" % (h["a"]["who"], h["b"]["who"]), ", ".join(h["files"]), "seen in a push" if h["by"] == "pushed" else "planned")}
                                 for h in d["collisions"]]
        self.meet_empty.visible = not d["collisions"]

    def _save(self, fields, said):
        if state.call("save_trust", self.crew["id"], fields) is not None:
            state.toast(said, "ok")
        self._load()

    def _lane(self, lane_id, on, **event_args):
        want = [c["id"] for c in self.d["columns"] if (on if c["id"] == lane_id else c["human"])]
        self._save({"human_columns": want}, "Lanes saved")

    @handle("tags_save", "click")
    def tags_save_click(self, **event_args):
        self._save({"tags": self.tags_box.text or ""}, "Tags saved")

    @handle("tags_box", "pressed_enter")
    def tags_box_pressed_enter(self, **event_args):
        self.tags_save_click()

    @handle("gate_box", "change")
    def gate_box_change(self, **event_args):
        self._save({"quality": self.gate_box.checked}, "Quality gate on" if self.gate_box.checked else "Quality gate off")

    @handle("budget_save", "click")
    def budget_save_click(self, **event_args):
        self._save({"budget": (self.budget_box.text or "").replace("$", "").replace(",", ".").strip()}, "Budget saved")

    @handle("budget_box", "pressed_enter")
    def budget_box_pressed_enter(self, **event_args):
        self.budget_save_click()
