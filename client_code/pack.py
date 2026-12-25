"""The Crew Pack on the page side (server: Pack.py). A pack belongs to a crew, so everyone in the crew has it.

    pack.status(crew_id)          {gate, on, price, crew, paid, free, ...}; gate False = everything is free
    pack.offer(crew_id, feature)  the offer dialog (Dialogs/PackOffer)
    pack.call(crew_id, feature, fn, *args)   like state.call, but a "needs the pack" reply opens the offer
"""
import anvil.server
from anvil import alert

from . import state


def status(crew_id):
    r = state.call_quiet("pack_status", crew_id)
    return r if isinstance(r, dict) and "gate" in r else {"gate": False, "on": True}


def offer(crew_id, feature=None):
    from .Dialogs.PackOffer import PackOffer
    s = state.call("pack_status", crew_id)
    if s:
        alert(PackOffer(crew_id=crew_id, status=s, feature=feature), buttons=[], role="app-dialog")


def call(crew_id, feature, fn, *args):
    r = anvil.server.call(fn, *args)
    if isinstance(r, dict) and r.get("ok") is False:
        if r.get("pack"):
            offer(crew_id, feature)
        else:
            state.toast(r.get("error") or "That didn't work.", "error")
        return None
    return r
