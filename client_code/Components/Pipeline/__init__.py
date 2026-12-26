from anvil import *
from anvil.js import window

from ._anvil_designer import PipelineTemplate
from ... import aa


class Pipeline(PipelineTemplate):
    """The 3D pipeline, drawn by the engine (window.AAND). draw(flow, agents, asleep): flow is Flow.snapshot() from the server.
    example(): the made-up crew visitors see. Data may arrive before or after the page is shown."""

    def __init__(self, **properties):
        self._args = None
        self._shown = False
        super().__init__(**properties)

    def draw(self, flow, agents=0, asleep=0, auto=True, link=True):
        self._args = (flow, {"agents": agents, "asleep": asleep, "auto": auto, "link": link})
        self._mount()

    def example(self):
        self._args = (None, {"agents": 3, "auto": True, "loop": True, "guest": True})
        self._mount()

    def _mount(self):
        if self._shown and self._args:
            flow, opts = self._args
            window.AAND.pipe(self.dom_nodes["el"], aa.js(flow) if flow else window.AAND.example(), aa.js(opts))

    @handle("", "show")
    def form_show(self, **event_args):
        self._shown = True
        self._mount()

    @handle("", "hide")
    def form_hide(self, **event_args):
        self._shown = False
