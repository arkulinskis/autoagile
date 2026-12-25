from anvil import *

from ._anvil_designer import GitHubTemplate
from ... import aa, state


class GitHub(GitHubTemplate):
    """#github: the crew's signed webhook. The owner connects it (the secret is shown once); everyone sees the last deliveries."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.crew = aa.need_crew(self)
        if not self.crew:
            return
        d = state.call("get_github", self.crew["id"])
        if d:
            self._show(d)

    def _show(self, d, secret=None):
        self.d = d
        self.sub.text = "Pull requests keep %s's board up to date" % self.crew["name"]
        self.sample.text = "Closes %s-12" % d["key"]
        self.pack_note.text = "" if d["pack"] else "This step is part of the Crew Pack; without it a merge is noted on the card."
        self.setup.visible = d["on"] and d["owner"]
        self.owner_acts.visible = d["owner"] and not d["demo"]
        self.connect.text = "Make a new address" if d["on"] else "Connect GitHub"
        self.connect.role = ["btn", "btn-sm"] if d["on"] else ["btn", "btn-primary", "ic-link"]
        self.disconnect.visible = d["on"]
        self.self_box.visible = d["on"] and d["owner"]
        self.self_merge.checked = d["self_merge"]
        log = d["deliveries"]
        if d["demo"]:
            self.state_text.text = "Demo crews can't be connected. Start your own crew first."
        elif d["on"]:
            self.state_text.text = "Connected. GitHub has called %s." % state.ago(log[0]["at"]) if log else "Waiting for GitHub's first call. Saving the webhook there sends one."
        else:
            self.state_text.text = "Not connected yet." if d["owner"] else "Not connected yet. The crew's owner can connect it."
        self.address.text = (d["base"] or aa.api_base()).rstrip("/") + d["path"]
        self.secret_box.visible = bool(secret)
        self.secret_gone.visible = not secret
        self.secret.text = secret or ""
        self.log_box.visible = bool(log)
        self.log_panel.items = [{"text": x["what"] + ": " + x["result"], "sub": state.ago(x["at"])} for x in log[:8]]

    @handle("connect", "click")
    def connect_click(self, **event_args):
        if self.d["on"] and not confirm("The old address and secret stop working right away.", title="Make a new address?",
                                        buttons=[("Cancel", False), ("Make a new one", True)], role="app-dialog"):
            return
        r = state.call("github_connect", self.crew["id"])
        if r:
            self._show(r["github"], r["secret"])

    @handle("disconnect", "click")
    def disconnect_click(self, **event_args):
        if confirm("Pull requests stop updating the board. Links already on cards stay.", title="Disconnect GitHub?",
                   buttons=[("Cancel", False), ("Disconnect", True)], role="app-dialog"):
            r = state.call("github_disconnect", self.crew["id"])
            if r:
                self._show(r["github"])

    @handle("self_merge", "change")
    def self_merge_change(self, **event_args):
        r = state.call("github_self_merge", self.crew["id"], self.self_merge.checked)
        if r:
            state.toast("Saved", "ok")
        else:
            self.self_merge.checked = not self.self_merge.checked

    @handle("copy_address", "click")
    def copy_address_click(self, **event_args):
        aa.copy(self.address.text)

    @handle("copy_secret", "click")
    def copy_secret_click(self, **event_args):
        aa.copy(self.secret.text)
