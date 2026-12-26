from anvil import *

from ._anvil_designer import ReceiptCardTemplate
from ... import aa, state

BY = {"both": "named by the agent, seen by GitHub", "agent": "named by the agent", "github": "seen by GitHub"}


FROM = {"agent": "reported by the agent", "github": "confirmed by GitHub", "board": "recorded by AutoAgile"}


class ReceiptCard(ReceiptCardTemplate):
    """A work receipt: who handed in, when, how it ended, the lines with their sources, the files and the pull requests.
    item = Receipts.receipt_dict from the server; title is optional (the public demo shows it)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        r = self.item
        self.title.visible = bool(r.get("title"))
        self.title.text = "%s: %s" % (r["key"], r.get("title"))
        state.heading(self.title, 3)
        self.who.text = "%s handed in %s" % (r["agent"], state.ago(r["created"]))
        self.outcome.text = r["outcome_text"]
        self.outcome.role = ["wr-out", "wr-" + r["outcome"]]
        self.lines_panel.items = state.grouped(r["lines"])
        files = r["files"]
        self.files_box.visible = bool(files)
        self.files_sum.text = "File list (%d)" % len(files)
        self.files_text.text = "\n".join("%s   %s" % (f["path"], BY[f["by"]]) for f in files)
        self.links_panel.visible = bool(r["pulls"])
        self.links_panel.items = [{"label": "%s #%s (%s)" % (p["repo"], p["n"], p["state"]), "url": p["url"], "i": i} for i, p in enumerate(r["pulls"]) if p["url"]]

    @handle("copy", "click")
    def copy_click(self, **event_args):
        """The receipt as Markdown, for a pull request or a chat. Every line keeps its source."""
        r = self.item
        out = ["**Work receipt, %s** (%s, %s)" % (r["key"], r["agent"], r["outcome_text"].lower()), ""]
        for x in r["lines"]:
            out.append("- %s: %s%s%s" % (x["label"], x["text"], " (%s)" % FROM[x["source"]] if x["source"] in FROM else "", ". " + x["warn"] if x["warn"] else ""))
        out += ["- Pull request: %s" % p["url"] for p in r["pulls"] if p["url"]]
        aa.copy("\n".join(out), "Receipt copied")
