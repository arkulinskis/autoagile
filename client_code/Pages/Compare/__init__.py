from anvil import *

from ._anvil_designer import CompareTemplate
from ... import aa, router, state


class Compare(CompareTemplate):
    """#compare lists the crew's comparisons; #compare/NOVA-12 puts the two attempts side by side. A person picks one, with a note
    if they like; the other is closed as Not picked. Starting one happens on the card."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.key = (args[0] if args else "").upper()
        self.sides_panel.add_event_handler("x-pick", self._pick)
        self._load()

    def _load(self):
        d = state.call("get_compare", self.crew["id"], self.key or None)
        if not d:
            self.view_box.visible = self.list_box.visible = self.demo_note.visible = False
            self.title.text = "No comparison here"
            self.sub.text = "This card isn't one of two attempts."
            return
        self.demo_note.visible = d["crew"]["demo"]
        v = d["view"]
        self.view_box.visible, self.list_box.visible, self.all_link.visible = bool(v), not v, bool(v)
        state.heading(self.title, 1)
        if not v:
            self.title.text, self.sub.text = "Two attempts, one pick", "%s: the same story, given to two agents" % d["crew"]["name"]
            self.pairs_panel.items = [{"key": p["key"], "text": p["title"], "go": "compare/" + p["key"], "cls": "warn" if p["open"] and p["in"] == 2 else "",
                                       "sub": "%s. %s" % (" and ".join(p["agents"]), "%s was picked" % p["picked"] if not p["open"] else "Both are in: pick one" if p["in"] == 2
                                                          else "%d of 2 handed in" % p["in"])} for p in d["pairs"]]
            self.pairs_empty.visible = not d["pairs"]
            return
        self.title.text = v["title"]
        self.sub.text = ("%s was picked by %s. The other attempt is closed." % (v["picked"], v["picked_by"]) if v["picked"] else "Started by %s %s" % (v["by"], state.ago(v["at"])))
        sides = self.sides = [s for s in v["sides"] if s]
        self.sides_panel.items = sides
        self.rows_panel.items = v["rows"]
        self.head_a.text, self.head_b.text = [(s["agent"] or {}).get("name", "Nobody") if s else "Deleted" for s in v["sides"]]
        waiting = [s for s in sides if not s["handed_in"]]
        self.wait_note.visible = bool(waiting) and not v["picked"]
        self.wait_note.text = "%s hasn't handed in yet. You can wait, or pick the one that is in." % " and ".join((s["agent"] or {}).get("name", "Nobody") for s in waiting)
        self.note_box.visible = self.cancel.visible = not v["picked"]
        state.set_control_attr(self.note, "aria-label", "Why this one (optional)")
        self.said.visible = bool(v["picked"] and v["note"])
        self.said.text = "Why: " + (v["note"] or "")

    def _pick(self, side, **event_args):
        name = side["agent"]["name"] if side.get("agent") else side["key"]
        if not confirm("%s moves to Done. The other attempt is closed as Not picked, with a kind note to its agent. Merging or deleting branches stays with you." % side["key"],
                       title="Pick %s's work?" % name, buttons=[("Cancel", False), ("Pick it", True)], role="app-dialog"):
            return
        r = state.call("pick_attempt", side["id"], self.note.text or "")
        if r:
            state.toast(r["message"], "ok")
        self._load()   # also after a refusal: somebody else may have picked first

    @handle("cancel", "click")
    def cancel_click(self, **event_args):
        if confirm("The first card goes on as a normal card. The second attempt is closed.", title="Call the comparison off?", buttons=[("Keep it", False), ("Call it off", True)], role="app-dialog"):
            r = state.call("cancel_compare", self.sides[0]["id"])
            if r:
                router.go("card", r["key"])
