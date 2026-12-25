from anvil import *

from ._anvil_designer import ShipLogTemplate
from ... import aa, pack, state


class ShipLog(ShipLogTemplate):
    """#shiplog: the weekly draft from finished cards. Tick and edit lines, copy them as Markdown (free) or publish them on
    the public page #shipped/<code> (Crew Pack). The published text is what was on this page, never the cards themselves."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        self.at = 0
        state.set_control_attr(self.intro, "aria-label", "Opening words")
        d = state.call("get_shiplog", self.crew["id"])
        if d:
            self._show(d)
            if not self.lines and len(d["weeks"]) > 1 and d["weeks"][1]["lines"]:
                self.pick(1)   # early in the week the last one is the one to write about

    def _show(self, d):
        self.d = d
        w = d["weeks"][self.at]
        pub = w["published"]
        names = ["This week", "Last week"]
        self.week_panel.items = [{"i": i, "text": names[i] if i < 2 else state.short_date(x["week"]), "on": i == self.at, "host": self} for i, x in enumerate(d["weeks"])]
        self.week_title.text = "Week of " + state.short_date(w["week"])
        state.heading(self.week_title, 2)
        self.lines = [dict(x) for x in w["lines"]]
        self.intro.text = pub["intro"] if pub else ""
        if pub:
            said = [x["text"] for x in pub["lines"]]
            for x in self.lines:
                x["on"] = x["text"] in said
        self.week_state.text = ("Published %s. Publishing again replaces it; check the ticks and the wording first." % state.ago(pub["at"])) if pub else "Draft. Features and fixes are ticked, chores are not."
        group = {g["id"]: g["name"] for g in d["groups"]}
        self.lines_panel.items = [dict(x, i=i, group_name=group[x["group"]], host=self) for i, x in enumerate(self.lines)]
        self.empty.visible = not self.lines
        self.acts.visible = bool(self.lines) or bool(pub)
        self.copy.visible = bool(self.lines)
        self.publish.visible = bool(self.lines) and not d["crew"]["demo"]
        self.publish.text = "Publish again" if pub else "Publish this week"
        self.unpublish.visible = bool(pub)
        code = d["code"]
        self.on_box.visible = bool(code)
        self.off_text.visible = not code
        if code:
            self.address.text = aa.page_url("shipped", code)
            state.set_attr(self.open_link, "href", "#shipped/" + code)
        elif d["crew"]["demo"]:
            self.off_text.text = "Demo crews can't publish. Start your own crew to share a ship log."
        else:
            self.off_text.text = "Off. Publishing a week makes a page with a private-looking address and an RSS feed, and you can switch it off at any time." + (
                "" if d["pack"] else " The page is part of the Crew Pack; writing and copying the draft is free.")

    def pick(self, i):
        self.at = i
        self._show(self.d)

    def set_line(self, i, field, value):
        self.lines[i][field] = value

    def _on(self):
        return [x for x in self.lines if x["on"] and (x["text"] or "").strip()]

    @handle("copy", "click")
    def copy_click(self, **event_args):
        out = ["## %s, week of %s" % (self.d["crew"]["name"], state.short_date(self.d["weeks"][self.at]["week"]))]
        if (self.intro.text or "").strip():
            out += ["", self.intro.text.strip()]
        for g in self.d["groups"]:
            mine = [x for x in self._on() if x["group"] == g["id"]]
            if mine:
                out += ["", "### " + g["name"]] + ["- " + x["text"].strip() for x in mine]
        aa.copy("\n".join(out) + "\n")

    @handle("publish", "click")
    def publish_click(self, **event_args):
        lines = [{"key": x["key"], "text": x["text"]} for x in self._on()]
        if not lines:
            state.toast("Tick at least one line to publish.", "error")
            return
        first = not self.d["code"]
        if first and not confirm("Anyone with the address can read these lines. Check that no private name or detail is in them.", title="Publish %s?" % state.plural(len(lines), "line"),
                                 buttons=[("Cancel", False), ("Publish", True)], role="app-dialog"):
            return
        r = pack.call(self.crew["id"], "The public ship log", "publish_week", self.crew["id"], self.d["weeks"][self.at]["week"], self.intro.text or "", lines)
        if r:
            state.toast("Published", "ok")
            self._show(r["log"])

    @handle("unpublish", "click")
    def unpublish_click(self, **event_args):
        r = state.call("unpublish_week", self.crew["id"], self.d["weeks"][self.at]["week"])
        if r:
            state.toast("That week is offline", "ok")
            self._show(r["log"])

    @handle("copy_link", "click")
    def copy_link_click(self, **event_args):
        aa.copy(self.address.text)

    @handle("copy_rss", "click")
    def copy_rss_click(self, **event_args):
        aa.copy(aa.api_base() + "/shiplog/" + self.d["code"])

    @handle("off_button", "click")
    def off_button_click(self, **event_args):
        if confirm("The address and the RSS feed stop working. Your weeks are kept, and publishing again makes a new address.", title="Switch the public page off?",
                   buttons=[("Cancel", False), ("Switch off", True)], role="app-dialog"):
            r = state.call("shiplog_off", self.crew["id"])
            if r:
                self._show(r["log"])
