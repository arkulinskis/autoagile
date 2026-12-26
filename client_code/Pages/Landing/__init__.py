from anvil import *

from ._anvil_designer import LandingTemplate
from ... import lifetime, state

# The app's video on the Addanapp YouTube channel (APP_MAKER/youtube/manifest.json), shown in the Watch section.
YT_VIDEO = "uHB2epkTH2U"
# The step-by-step how-to video (APP_MAKER/youtube/watch_both.py), the second frame in the Watch section.
YT_HOWTO = "YX-Va7lk-RA"
# A made-up receipt (Items/ReceiptLine), the same as on the example crew's card NOVA "Collapse repeated join messages".
RECEIPT = [
    {"label": "Files changed", "text": "2 files", "source": "agent"},
    {"label": "Files changed", "text": "3 files, +64 and -18 lines", "source": "github", "warn": "The agent named 2 files, GitHub counts 3."},
    {"label": "Tests", "text": "41 passed, 0 failed (npm test)", "source": "agent"},
    {"label": "Cost", "text": "$1.20", "source": "agent"},
    {"label": "Reviewed by", "text": "Nobody yet", "source": "none"},
]


class Landing(LandingTemplate):
    """#landing (Persuade): the promise, the 3D pipeline of a made-up crew (Components/Pipeline.example), the Watch section, the four levels, a live complexity-gates widget (Components/Gates with the built-in
    copy of Gates.py's config: visitors can't call the server), the agent API, features, FAQ. Static copy lives in the
    template."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        me = state.me()
        self.guest_cta.visible = not me
        self.member_cta.visible = bool(me)
        self.band_guest.visible = not me
        self.band_member.visible = bool(me)
        self.pipe.example()
        self.receipt_panel.items = state.grouped(RECEIPT)
        self.price_box.visible = False   # shown once a price exists (form_show asks)
        self.gates.answers = {"scope": 1, "clarity": 0, "novelty": 1, "deps": 0, "risk": 1}
        self.dom_nodes["yt_cover"].addEventListener("click", self._play)
        self.dom_nodes["yt_cover_howto"].addEventListener("click", self._play_howto)

    @handle("", "show")
    def form_show(self, **event_args):
        s = lifetime.status()
        self.price_box.visible = bool(s.get("gate"))
        self.price.text = "$%s once" % s.get("price")

    def _play(self, event):
        """Swap the video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_VIDEO + '?autoplay=1&rel=0&playsinline=1" '
            'title="AutoAgile video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')


    def _play_howto(self, event):
        """Swap the how-to video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame_howto"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_HOWTO + '?autoplay=1&rel=0&playsinline=1" '
            'title="AutoAgile how-to video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')
