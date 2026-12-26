"""Server tests against the strict mock of Anvil (tools/testing/mock).

    python tools/testing/test_server.py          -> prints ALL OK, or the first failure   (no -I: reads anvil.yaml)

call(name, ...) runs a server function the way the browser does: by name, with require_user enforced,
and the reply must be JSON (a datetime or a row in a reply fails here, like it would break the page).
Add tests for every new server function: the happy path, bad input, and someone who isn't allowed.
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")  # the mock's tables follow the app's own schema
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
import anvil.secrets  # noqa: E402
anvil.secrets.SECRETS["admin_emails"] = "admin@example.com"  # the App Secret, faked
from anvil.tables import app_tables as T  # noqa: E402

M = {p.stem: importlib.import_module("app." + p.stem) for p in sorted((PROJECT / "server_code").glob("*.py"))}
now = dt.datetime.now(dt.timezone.utc)


def call(name, *args):
    r = anvil.server.call(name, *args)
    json.dumps(r)  # strict: must be JSON-able
    return r


def as_user(row):
    anvil.users.CURRENT[0] = row
    anvil.server.session.use(row.get_id() if row is not None else None)


def denied(name, *args):
    try:
        call(name, *args)
    except anvil.server.PermissionDenied:
        return True
    return False


def ok(r, msg=""):
    assert isinstance(r, dict) and r.get("ok"), (msg, r)
    return r


def bad(r, msg=""):
    assert isinstance(r, dict) and r.get("ok") is False and r.get("error"), (msg, r)
    return r


def person(email, name=None, **kw):
    return T.users.add_row(email=email, enabled=True, signed_up=now, display_name=name, **kw)


# ---------------------------------------------------------------------------------- accounts
admin = person("admin@example.com", "The Admin")
ana = person("ana@example.com", "Ana")
bob = person("bob@example.com")

as_user(None)
assert call("get_me") is None
assert denied("update_profile", "X")
as_user(admin)
assert call("get_me")["is_admin"] is True, "ADMIN_EMAILS become admins on first sign-in"
as_user(ana)
me = call("get_me")
assert me["name"] == "Ana" and me["is_admin"] is False
assert ana["last_seen"] is not None
as_user(bob)
assert call("get_me")["name"] == "Bob", "a name comes from the email when none is set"
bad(call("update_profile", " x "))
assert ok(call("update_profile", "  Bob   Stone "))["me"]["name"] == "Bob Stone"

# ---------------------------------------------------------------------------------- feedback
as_user(None)
bad(call("submit_feedback", "bug", "hi"))
ok(call("submit_feedback", "bug", "The button is broken", "guest@example.com", {"page": "#home", "evil": "x" * 9999}))
fb = T.feedback.search()[0]
assert fb["name"] == "Guest" and fb["email"] == "guest@example.com" and "evil" not in fb["context"] and fb["status"] == "new"
for i in range(4):
    ok(call("submit_feedback", "idea", "Idea number %d" % i))
bad(call("submit_feedback", "idea", "One too many this hour"), "rate limit")
as_user(ana)
ok(call("submit_feedback", "nonsense-kind", "Signed-in feedback"))
assert T.feedback.get(message="Signed-in feedback")["kind"] == "other"
assert denied("list_feedback")
as_user(admin)
lst = call("list_feedback")
assert lst["counts"]["new"] == 6 and len(lst["items"]) == 6
fid = lst["items"][0]["id"]
ok(call("set_feedback_status", fid, "done", "Fixed it"))
assert call("list_feedback", "done")["items"][0]["note"] == "Fixed it"
bad(call("set_feedback_status", fid, "weird"))
bad(call("set_feedback_status", "nope", "done"))
ok(call("delete_feedback", fid))
assert len(call("list_feedback")["items"]) == 5

# ---------------------------------------------------------------------------------- admin
as_user(ana)
for fn, args in [("admin_overview", ()), ("list_users", ()), ("set_admin", (bob.get_id(), True)), ("demo_load", ()), ("demo_remove", ())]:
    assert denied(fn, *args), fn
as_user(admin)
ov = call("admin_overview")
assert ov["users"] == 3 and ov["admins"] == 1 and ov["feedback_new"] == 5
assert len(call("list_users")["users"]) == 3 and len(call("list_users", "bob")["users"]) == 1
ok(call("set_admin", bob.get_id(), True))
assert bob["is_admin"] is True
bad(call("set_admin", admin.get_id(), False), "can't remove your own admin")
ok(call("set_enabled", bob.get_id(), False))
assert bob["enabled"] is False
bad(call("set_enabled", admin.get_id(), False))
ok(call("set_enabled", bob.get_id(), True))
ok(call("set_admin", bob.get_id(), False))
assert bob["is_admin"] is False

C_row = M["common"].row_by_id

# ---------------------------------------------------------------------------------- gates (pure)
G = M["Gates"]
assert G.score({})["complete"] is False
assert G.score({g: 0 for g in G.GATE_IDS})["points"] == 1
assert G.score({g: 0 for g in G.GATE_IDS})["fit"] == "solo"
s = G.score(dict({g: 0 for g in G.GATE_IDS}, risk=3))
assert s["points"] == 5 and s["floored"], "a red answer raises the floor"
s = G.score(dict({g: 1 for g in G.GATE_IDS}, clarity=3))
assert s["verdict"] == "spike" and s["fit"] == "human"
assert G.score({g: 3 for g in G.GATE_IDS})["verdict"] == "spike", "unknown clarity beats size"
s = G.score(dict({g: 3 for g in G.GATE_IDS}, clarity=2))
assert s["points"] == 21 and s["verdict"] == "split"
assert G.clean({"scope": 7, "risk": True, "verify": 2, "bogus": 1}) == {"verify": 2}
for pts in (1, 2, 3, 5, 8, 13, 21):  # the demo generator can hit every rung
    a = M["DemoData"].gates_for(__import__("random").Random(pts), pts)
    assert G.score(a)["points"] == pts, pts

# ---------------------------------------------------------------------------------- demo data + crews
as_user(None)
assert denied("my_crews")
as_user(ana)
crews = call("my_crews")["crews"]
assert M["DemoData"].state() == "loaded", "demo loads on first visit"
keys = [c["key"] for c in crews]
assert keys == ["NOVA", "PIXL"] and all(c["demo"] and c["role"] == "sandbox" for c in crews), keys
nova = [c for c in crews if c["key"] == "NOVA"][0]["id"]
pixl = [c for c in crews if c["key"] == "PIXL"][0]["id"]
gc = call("get_crew", nova)
assert gc["crew"]["level"] == 4 and gc["maturity"]["next"] is None and gc["crew"]["join_code"] is None
assert len(gc["crew"]["agents"]) == 3 and gc["crew"]["can_admin"] is False
mp = call("get_crew", pixl)["maturity"]["next"]
assert mp["n"] == 2 and mp["passed"] == 4 and not mp["eligible"], mp
assert denied("update_crew", nova, {"name": "Hijacked"}), "sandbox guests can't rename demo crews"
ok(call("update_crew", pixl, {"wip": {"doing": 4}}))
assert denied("delete_crew", nova, "NOVA")

bad(call("create_crew", "x"))
bad(call("create_crew", "Rocket", "9X"))
mine = ok(call("create_crew", "Team Rocket", "rkt!", "Blast off", 3))["crew"]
assert mine["key"] == "RKT" and mine["level"] == 1 and mine["role"] == "owner", mine
rkt = mine["id"]
assert [c["key"] for c in call("my_crews")["crews"]][0] == "RKT", "own crews first"
code = call("get_crew", rkt)["crew"]["join_code"]
assert len(code) == 6
as_user(bob)
assert denied("get_board", rkt), "outsiders can't see a crew"
bad(call("join_crew", "NOPE00"))
ok(call("join_crew", code.lower()))
assert call("get_crew", rkt)["crew"]["role"] == "member"
assert denied("update_crew", rkt, {"name": "Bob's crew"}), "members can't rename"
ok(call("update_crew", rkt, {"sprint_days": 7, "dod": ["Tests pass", ""], "agent_rules": "Be nice."}))
bad(call("update_crew", rkt, {"sprint_days": 5}))
assert denied("new_join_code", rkt)
as_user(ana)
c2 = ok(call("new_join_code", rkt))["code"]
assert c2 != code
bad(call("leave_crew", rkt), "owners can't leave")

# ---------------------------------------------------------------------------------- cards
bad(call("quick_add", rkt, "x"))
r = ok(call("quick_add", rkt, "Fix login timeout #bug !1 ~3 @bob #auth"))["card"]
assert r["key"] == "RKT-1" and r["type"] == "bug" and r["priority"] == 1 and r["points"] == 3 and r["labels"] == ["auth"], r
assert r["assignee"]["name"] == "Bob Stone", r["assignee"]
c1 = r["id"]
r = ok(call("quick_add", rkt, "Write the onboarding guide @me"))["card"]
assert r["assignee"]["name"] == "Ana" and r["points"] is None
c2id = r["id"]
b = call("get_backlog", rkt)
assert [c["key"] for c in b["cards"]] == ["RKT-1", "RKT-2"] and b["sprints"] == [] and b["gates"]["gates"]
ok(call("rank_card", c2id, c1))
assert [c["key"] for c in call("get_backlog", rkt)["cards"]] == ["RKT-2", "RKT-1"], "re-ranked"
card = ok(call("get_card", rkt, "RKT-1"))["card"]
assert card["gate"]["complete"] is False and card["readiness"]["ready"] is False
bad(call("get_card", rkt, "NOVA-1"))
bad(call("update_card", c1, {"title": "x"}))
bad(call("update_card", c1, {"type": "epic"}))
bad(call("update_card", c1, {"points": 4}))
bad(call("update_card", c1, {"assignee": {"kind": "user", "id": admin.get_id()}}), "assignees must be in the crew")
long_body = "The login form times out after 30 seconds on slow networks. Raise it and show a retry button."
card = ok(call("update_card", c1, {"body": long_body, "acceptance": [{"text": "Timeout is 90 s"}, "Retry button shows", {"text": ""}],
                                   "links": [{"label": "Bad", "url": "javascript:alert(1)"}, {"url": "https://example.com/pr/1"}],
                                   "labels": ["auth", " ", "login"], "blocked": True, "blocked_reason": "Waiting for design"}))["card"]
assert len(card["acceptance"]) == 2 and len(card["links"]) == 1 and card["labels"] == ["auth", "login"] and card["blocked"]
bad(call("estimate_card", c1, {"scope": 1}))
est = ok(call("estimate_card", c1, {"scope": 1, "clarity": 0, "novelty": 0, "deps": 0, "risk": 1, "verify": 0}))
assert est["gate"]["points"] == 2 and est["card"]["points_src"] == "gates" and est["gate"]["fit"] == "solo"
assert est["card"]["readiness"]["passed"] == 5, "blocked is the only failing check"
ok(call("update_card", c1, {"blocked": False}))
assert ok(call("get_card", rkt, "1"))["card"]["agent_ready"] is True
ok(call("add_comment", c1, "Looks good"))
bad(call("add_comment", c1, "  "))
mv = ok(call("move_card", c1, "ready"))
bad(call("move_card", c1, "limbo"))
board = call("get_board", rkt)
assert [c["key"] for c in board["columns"]["ready"]] == ["RKT-1"] and board["sprint"] is None and board["wip"]["doing"] == 4
ok(call("move_card", c1, "doing"))
row = T.cards.get_by_id(c1)
assert row["started"] is not None and row["done_at"] is None
ok(call("move_card", c1, "done"))
assert T.cards.get_by_id(c1)["done_at"] is not None
ok(call("move_card", c1, "review"))
assert T.cards.get_by_id(c1)["done_at"] is None, "leaving Done clears done_at"
evs = ok(call("get_card", rkt, "RKT-1"))["events"]
assert any(e["kind"] == "comment" for e in evs) and any(e["kind"] == "move" for e in evs)
brief = ok(call("agent_brief", c1, "https://my.app/_/api"))["markdown"]
assert "# RKT-1" in brief and "Timeout is 90 s" in brief and "https://my.app/_/api/agent/submit" in brief and "Be nice." in brief and "Tests pass" in brief
as_user(admin)
assert denied("get_card", rkt, "RKT-1") and denied("update_card", c1, {"title": "Nope nope"}) and denied("move_card", c1, "done")
as_user(ana)

# ---------------------------------------------------------------------------------- levels
bad(call("set_level", rkt, 3), "one step at a time")
bad(call("set_level", rkt, 2), "not eligible without force")
lv = ok(call("set_level", rkt, 2, True))
assert lv["forced"] and call("get_crew", rkt)["crew"]["level_log"][-1]["forced"] is True
bad(call("set_level", rkt, 9))

# ---------------------------------------------------------------------------------- sprints
ok(call("move_card", c2id, "backlog"))
sp = ok(call("create_sprint", rkt, "Ship the login fix"))["sprint"]
assert sp["name"] == "Sprint 1" and sp["state"] == "planned"
bad(call("start_sprint", sp["id"]), "empty sprints can't start")
ok(call("update_card", c2id, {"sprint_id": sp["id"]}))
assert T.cards.get_by_id(c2id)["status"] == "ready", "adding to a sprint makes a card Ready"
ok(call("quick_add", rkt, "Polish the login copy ~2", sp["id"]))
started = ok(call("start_sprint", sp["id"]))
assert started["sprint"]["state"] == "active" and started["sprint"]["committed"] == 2 and started["unestimated"] == 1
bad(call("start_sprint", sp["id"]))
board = call("get_board", rkt)
assert board["sprint"]["name"] == "Sprint 1" and sum(len(v) for v in board["columns"].values()) == 2, "the board shows the sprint"
bl = call("get_backlog", rkt)
assert bl["sprints"][0]["state"] == "active" and len(bl["sprints"][0]["cards_list"]) == 2
polish = [c for c in bl["sprints"][0]["cards_list"] if c["points"] == 2][0]
ok(call("move_card", polish["id"], "done"))
planned2 = ok(call("create_sprint", rkt))["sprint"]
bad(call("save_retro", planned2["id"], {"louder": ["x"]}), "planned sprints have no retro")
closed = ok(call("close_sprint", sp["id"], "next"))
assert closed["done_points"] == 2 and closed["carried"] == 1 and closed["carried_to"] == "Sprint 2", closed
bad(call("close_sprint", sp["id"]))
retro = ok(call("save_retro", sp["id"], {"louder": ["Pairing", ""], "mute": ["Meetings"], "remix": [], "actions": [{"text": "Fewer meetings", "done": 1}, {"text": ""}]}))["retro"]
assert retro["louder"] == ["Pairing"] and retro["actions"] == [{"text": "Fewer meetings", "done": True}]
gs = call("get_sprint", sp["id"])
assert gs["sprint"]["retro"]["mute"] == ["Meetings"] and gs["burndown"]
s2 = [s for s in call("get_plan", rkt)["sprints"] if s["name"] == "Sprint 2"][0]
bad(call("delete_sprint", sp["id"]), "closed sprints stay")
ok(call("delete_sprint", s2["id"]))
assert T.cards.get_by_id(c2id)["sprint"] is None
as_user(bob)
ok(call("update_sprint", call("get_plan", rkt)["sprints"][0]["id"], {"goal": "Bob's goal"}))
as_user(admin)
assert denied("close_sprint", sp["id"]) and denied("create_sprint", rkt)
as_user(ana)

# ---------------------------------------------------------------------------------- plans + epics
plan = call("get_plan", nova)
assert plan["level"] == 4 and len(plan["velocity"]) == 8 and plan["active"]["name"] == "Sprint 9" and plan["active"]["burndown"]
assert len(plan["quarter"]["slots"]) == 6 and plan["quarter"]["epics"], "quarter forecast"
assert {e["confidence"] for e in plan["quarter"]["epics"]} >= {"safe", "nofit"}
assert len(plan["year"]["quarters"]) == 4 and any(q["over"] for q in plan["year"]["quarters"]), "an overbooked quarter in the demo"
pp = call("get_plan", pixl)
assert pp["capacity_source"].startswith("Kanban") and pp["velocity"] == []
bad(call("save_epic", rkt, None, {"title": "x"}))
bad(call("save_epic", rkt, None, {"title": "Login 2.0", "quarter": "2027-Q9"}))
bad(call("save_epic", rkt, None, {"title": "Login 2.0", "size": "XXL"}))
ep = ok(call("save_epic", rkt, None, {"title": "Login 2.0", "size": "L", "quarter": "2027-Q1"}))["epic"]
assert ep["remaining"] == 55 and ep["sized_by"] == "size"
ep2 = ok(call("save_epic", rkt, None, {"title": "Signup"}))["epic"]
ok(call("update_card", c1, {"epic_id": ep["id"]}))
ok(call("rank_epic", ep2["id"], "up"))
assert [e["title"] for e in call("get_plan", rkt)["epics"]] == ["Signup", "Login 2.0"]
ok(call("save_epic", rkt, ep["id"], {"status": "active", "color": M["Model"].COLORS[1]}))
bad(call("save_epic", rkt, ep["id"], {"color": "#123456"}))
bad(call("save_epic", nova, ep["id"], {"title": "Moved"}), "epics stay in their crew")
ok(call("delete_epic", ep2["id"]))
as_user(admin)
assert denied("get_plan", rkt) and denied("delete_epic", ep["id"]) and denied("save_epic", rkt, None, {"title": "Spy"})
as_user(ana)

# ---------------------------------------------------------------------------------- deck + insights
dk = call("get_deck", nova)
assert dk["sprint"]["name"] == "Sprint 9" and dk["ticker"] and dk["review"] and dk["stats"]["done"] > 50
assert any("review" in a["text"] for a in dk["alerts"]), dk["alerts"]
assert call("get_deck", pixl)["level"]["name"] == "KANBAN"
ins = call("get_insights", nova)
assert len(ins["throughput"]) == 12 and ins["p50"] and ins["p85"] >= ins["p50"] and len(ins["velocity"]) == 8 and len(ins["cfd"]) == 10
assert ins["gates"]["rows"] and ins["split"]["agent_points"] > 0
as_user(admin)
assert denied("get_deck", rkt) and denied("get_insights", rkt)
as_user(ana)

# ---------------------------------------------------------------------------------- agents
AG = M["Agents"]
bad(call("create_agent", rkt, "x"))
na = ok(call("create_agent", rkt, "Claude", "Claude Code", 1))
tok, aid = na["token"], na["agent"]["id"]
assert tok.startswith("aa_") and na["agent"]["token_hint"] == tok[-4:] and T.agents.get_by_id(aid)["token_hash"] != tok
bad(call("create_agent", rkt, "Claude"), "names are unique per crew")
assert call("get_agents", rkt)["agents"][0]["state"] == "idle"
# a card an agent can take: estimated solo, criteria, description, Ready
ready = ok(call("quick_add", rkt, "Add a remember-me checkbox"))["card"]["id"]
ok(call("update_card", ready, {"body": long_body, "acceptance": ["Checkbox shows", "Session lasts 30 days"]}))
ok(call("estimate_card", ready, {"scope": 1, "clarity": 0, "novelty": 1, "deps": 0, "risk": 0, "verify": 1}))
ok(call("move_card", ready, "ready"))
agent_row = T.agents.get_by_id(aid)
assert AG.agent_op(agent_row, "teleport")["ok"] is False
who = AG.agent_op(agent_row, "whoami")
assert who["crew"]["key"] == "RKT" and who["house_rules"] == "Be nice."
nx = AG.agent_op(agent_row, "next", base="https://x.app/_/api")
assert nx["card"]["key"] == "RKT-4" and "remember-me" in nx["card"]["brief"], nx
assert AG.agent_op(agent_row, "claim", {"key": "RKT-999"})["status"] == 404
assert AG.agent_op(agent_row, "claim", {"key": "RKT-2"})["status"] == 409, "only Ready cards"
cl = AG.agent_op(agent_row, "claim", {"key": "RKT-4"})
assert cl["ok"] and T.cards.get_by_id(ready)["status"] == "doing" and T.cards.get_by_id(ready)["assignee_agent"] == agent_row
ok(call("move_card", c2id, "ready"))
assert AG.agent_op(agent_row, "claim", {"key": "RKT-2"})["status"] == 409, "its own WIP limit"
assert AG.agent_op(agent_row, "log", {"key": "RKT-4", "text": ""})["ok"] is False
assert AG.agent_op(agent_row, "log", {"key": "RKT-4", "text": "Found the session code"})["ok"]
assert AG.agent_op(agent_row, "check", {"key": "RKT-4", "index": 5})["ok"] is False
assert AG.agent_op(agent_row, "check", {"key": "RKT-4", "index": 0})["acceptance"][0]["done"] is True
assert AG.agent_op(agent_row, "check", {"key": "RKT-2", "index": 0})["status"] == 403, "not its card"
assert AG.agent_op(agent_row, "submit", {"key": "RKT-4", "summary": "short"})["ok"] is False
sub = AG.agent_op(agent_row, "submit", {"key": "RKT-4", "summary": "Added the checkbox; tests pass.", "links": [{"label": "PR 7", "url": "https://example.com/pr/7"}]})
assert sub["ok"] and sub["warning"] and T.cards.get_by_id(ready)["status"] == "review" and T.cards.get_by_id(ready)["review_at"]
assert AG.agent_op(agent_row, "submit", {"key": "RKT-4", "summary": "Again and again"})["status"] == 409
pr = AG.agent_op(agent_row, "propose", {"title": "Rate-limit the login endpoint", "type": "task", "body": "Saw brute force risk."})
assert pr["ok"] and pr["card"]["labels"] == ["agent-proposed"] and pr["card"]["status"] == "backlog"
assert "RKT-4" in [c["key"] for c in AG.agent_op(agent_row, "cards", {"status": "review"})["cards"]]
assert AG.agent_op(agent_row, "cards", {"status": "nope"})["ok"] is False
assert call("get_agents", rkt)["review"][0]["key"] == "RKT-4"
ok(call("update_agent", aid, {"active": False}))
assert AG.agent_op(agent_row, "next")["status"] == 423, "paused agents can't work"
ok(call("update_agent", aid, {"active": True, "max_wip": 9, "name": "Claude Code"}))
assert T.agents.get_by_id(aid)["max_wip"] == 5
# the console runs the same operations by text
con = call("agent_console", aid, "help")
assert any(l.startswith("claim") for l in con["lines"])
con = call("agent_console", aid, "claim RKT-404")
assert con["result"]["ok"] is False and "No card" in con["result"]["error"]
con = call("agent_console", aid, "log RKT-4 waiting for review")
assert con["result"]["ok"]
# HTTP API with a real token
anvil.server.request.headers = {"Authorization": "Bearer " + tok}
anvil.server.request.body = None
resp = anvil.server.ENDPOINTS["/agent/whoami"]()
assert resp.status == 200 and json.loads(resp.body)["agent"]["name"] == "Claude Code"
anvil.server.request.headers = {"authorization": "Bearer aa_wrong"}
assert anvil.server.ENDPOINTS["/agent/next"]().status == 401
anvil.server.request.headers = {}
anvil.server.request.body = json.dumps({"key": "RKT-4", "text": "via http"})
resp = anvil.server.ENDPOINTS["/agent/log"](token=tok)
assert resp.status == 200, resp.body
anvil.server.request.body = json.dumps({"key": "RKT-404"})
assert anvil.server.ENDPOINTS["/agent/claim"](token=tok).status == 404
assert json.loads(anvil.server.ENDPOINTS["/agent/manifest"]().body)["ops"]
rot = ok(call("rotate_token", aid))
assert rot["token"] != tok and AG.agent_for_token(tok) is None and AG.agent_for_token(rot["token"]) is not None
# a human approves agent work
ok(call("move_card", ready, "done"))
assert T.cards.get_by_id(ready)["done_at"] is not None
as_user(admin)
assert denied("create_agent", rkt, "Spy") and denied("agent_console", aid, "next") and denied("rotate_token", aid) and denied("delete_agent", aid)
as_user(ana)
ok(call("move_card", c2id, "ready"))
ok(call("delete_agent", aid))
assert C_row(T.agents, aid) is None
assert any(e["text"].startswith("[Claude Code]") for e in T.events.search(actor_agent=None)), "the agent's events keep their text"
# demo agents work from the console too
claude_demo = [a for a in call("get_agents", nova)["agents"] if a["name"] == "Claude"][0]
assert call("agent_console", claude_demo["id"], "next")["result"]["ok"]

# ---------------------------------------------------------------------------------- board columns
as_user(ana)
team_row = T.teams.get_by_id(rkt)
cols = call("get_crew", rkt)["crew"]["columns"]
assert [c["id"] for c in cols] == ["ready", "doing", "review", "done"]
bad(call("save_columns", rkt, [{"id": "ready", "name": "Ready", "stage": "ready"}]), "every stage keeps a column")
bad(call("save_columns", rkt, [{"name": "", "stage": "ready"}] + cols[1:]))
bad(call("save_columns", rkt, "nope"))
newcols = ok(call("save_columns", rkt, cols[:1] + [{"id": "doing", "name": "Build", "stage": "doing"},
                                                   {"name": "Test", "stage": "doing", "wip": 1}] + cols[2:]))["columns"]
test_id = [c for c in newcols if c["name"] == "Test"][0]["id"]
assert [c["stage"] for c in newcols] == ["ready", "doing", "doing", "review", "done"] and test_id.startswith("c")
ok(call("move_card", c2id, "doing"))
assert T.cards.get_by_id(c2id)["column"] is None
bc = call("get_board", rkt)["board_columns"]
assert [len(c["cards"]) for c in bc if c["stage"] == "doing"] == [1, 0] and bc[1]["split"] and bc[2]["limit"] == 1, bc
ok(call("move_card", c2id, test_id))
assert T.cards.get_by_id(c2id)["column"] == test_id and T.cards.get_by_id(c2id)["status"] == "doing"
assert any("Build -> Test" in (e["text"] or "") for e in T.events.search(card=T.cards.get_by_id(c2id)))
assert ok(call("move_card", c1, test_id))["over_wip"] is True, "the column's own WIP limit counts"
bad(call("move_card", c2id, "nowhere"))
ok(call("save_columns", rkt, cols))
assert T.cards.get_by_id(c2id)["column"] is None, "cards of a removed column go to the stage's first column"
assert c2id in [c["id"] for c in call("get_board", rkt)["board_columns"][1]["cards"]]
ok(call("move_card", c2id, "ready"))
ok(call("move_card", c1, "review"))
as_user(admin)
assert denied("save_columns", rkt, cols)
as_user(ana)

# ---------------------------------------------------------------------------------- command palette search
assert call("search_cards", rkt, "rkt-2")["cards"][0]["key"] == "RKT-2"
assert call("search_cards", rkt, "remember")["cards"][0]["key"] == "RKT-4"
assert call("search_cards", rkt, "  ")["cards"] == []
as_user(admin)
assert denied("search_cards", rkt, "x")
as_user(ana)

# ---------------------------------------------------------------------------------- alerts
import anvil.email as EMAIL  # noqa: E402
import anvil.http as HTTP  # noqa: E402
assert len(T.alerts.search(team=team_row, kind="submitted")) == 1, "an agent's hand-in raised an alert"
al = call("get_alerts", rkt)
assert al["can_edit"] and al["member"] and al["settings"]["review_hours"] == 24 and al["history"]
for url in ("http://example.com/hook", "https://127.0.0.1/hook", "https://localhost/x", "https://box.internal/x", "https://10.0.0.8/x", "ftp://x.com"):
    bad(call("save_alerts", rkt, {"webhook": url}), url)
bad(call("save_alerts", rkt, {"review_hours": 0}))
bad(call("save_alerts", rkt, {"format": "fax"}))
bad(call("test_alerts", rkt), "no webhook yet")
ok(call("save_alerts", rkt, {"webhook": "https://hooks.example.com/T1/abc", "format": "slack", "review_hours": 2,
                             "kinds": {"wip": False}}))
HTTP.REPLIES["https://hooks.example.com/"] = "ok"
ok(call("test_alerts", rkt))
assert json.loads(HTTP.CALLS[-1]["data"])["text"].startswith("*AutoAgile // RKT")
ok(call("set_notify", rkt, True))
n_calls, n_mail = len(HTTP.CALLS), len(EMAIL.OUTBOX)
ok(call("update_card", c2id, {"blocked": True, "blocked_reason": "Waiting for the API key"}))
assert len(HTTP.CALLS) == n_calls + 1 and "blocked" in json.loads(HTTP.CALLS[-1]["data"])["text"]
assert len(EMAIL.OUTBOX) == n_mail + 1 and EMAIL.OUTBOX[-1]["to"] == "ana@example.com"
ok(call("update_card", c2id, {"blocked": False}))
T.cards.get_by_id(c1)["review_at"] = now - dt.timedelta(hours=5)
team_row["alerts_checked"] = None
call("get_deck", rkt)
waits = [a for a in call("get_alerts", rkt)["history"] if a["kind"] == "review_wait"]
assert len(waits) == 1 and waits[0]["card"]["key"] == "RKT-1" and waits[0]["sent"]["webhook"] == "sent", waits
assert M["Alerts"].sweep(team_row, force=True) == [], "a standing condition is announced once"
HTTP.REPLIES["https://hooks.example.com/"] = HTTP.HttpError(500)
fr = M["Alerts"].fire(team_row, "blocked", "blocked:test", "A test block")
assert fr["sent"]["webhook"].startswith("failed"), "a broken webhook never breaks the page"
bad(call("test_alerts", rkt))
HTTP.REPLIES["https://hooks.example.com/"] = "ok"
assert M["Alerts"].fire(team_row, "wip", "wip:x", "switched off") is None, "switched-off kinds are not recorded"
as_user(bob)
assert denied("save_alerts", rkt, {"review_hours": 5}) and denied("test_alerts", rkt)
assert call("get_alerts", rkt)["settings"]["webhook"] == "set", "members don't see the webhook address"
ok(call("set_notify", rkt, False))
as_user(ana)
assert denied("save_alerts", nova, {"review_hours": 5})
bad(call("set_notify", nova, True))
na_ = call("get_alerts", nova)
assert not na_["can_edit"] and len(na_["history"]) >= 3 and all(h["sent"].get("skipped") for h in na_["history"])
as_user(admin)
assert denied("get_alerts", rkt) and denied("set_notify", rkt, True)
bad(call("save_alerts", nova, {"webhook": "https://hooks.example.com/demo"}), "demo crews never send")
as_user(ana)

# ---------------------------------------------------------------------------------- requests
rq = call("get_requests", rkt)
code = rq["ask_code"]
assert len(code) == 8 and rq["requests"] == [] and rq["promise_days"] == 14 and rq["can_admin"]
as_user(admin)  # an outsider with the ask link
assert denied("get_requests", rkt)
bad(call("ask_page", "WRONGCOD"))
pg = ok(call("ask_page", code.lower()))
assert pg["crew"]["name"] == "Team Rocket" and pg["crew"]["id"] is None, "people with the link never get the crew id"
bad(call("submit_request", "Hi", "", None, code))
r1 = ok(call("submit_request", "Export the board as PDF", "For our weekly report.", None, code))["request"]
assert r1["votes"] == 1 and r1["voted"] and r1["mine"] and r1["due_in"] == 14 and not r1["overdue"]
bad(call("submit_request", "export the board as pdf", "", None, code), "a duplicate points to the open one")
assert denied("vote_request", r1["id"], True), "voting needs the link or the crew"
ok(call("vote_request", r1["id"], False, code))
assert T.requests.get_by_id(r1["id"])["votes"] == []
assert denied("answer_request", r1["id"], "accepted")
as_user(bob)
ok(call("vote_request", r1["id"], True))
bad(call("answer_request", r1["id"], "declined", "no"), "a no needs a reason")
bad(call("answer_request", r1["id"], "maybe"))
acc = ok(call("answer_request", r1["id"], "accepted", "Next sprint."))["request"]
assert acc["status"] == "accepted" and acc["card"]["status"] == "backlog" and acc["answered_by"] == "Bob Stone", acc
crd = M["Model"].card_by_key(team_row, acc["card"]["key"])
assert crd["source"].startswith("request:") and "request" in crd["labels"] and "Next sprint." in crd["body"]
ok(call("answer_request", r1["id"], "accepted"))
assert len([c for c in T.cards.search(team=team_row) if (c["source"] or "").startswith("request:")]) == 1, "no second card"
r2 = ok(call("submit_request", "Dark mode please", "", rkt))["request"]
T.requests.get_by_id(r2["id"])["created"] = now - dt.timedelta(days=20)
team_row["alerts_checked"] = None
deck = call("get_deck", rkt)
assert deck["requests"]["late"] == 1 and deck["requests"]["open"] == 1 and any(a["go"] == "requests" for a in deck["alerts"])
assert len(T.alerts.search(team=team_row, kind="request")) == 1
ok(call("update_crew", rkt, {"promise_days": 30}))
bad(call("update_crew", rkt, {"promise_days": 10}))
assert call("get_requests", rkt)["requests"][0]["overdue"] is False, "a longer promise moves the clock"
st = call("get_requests", rkt)["stats"]
assert st["answered"] == 1 and st["open"] == 1 and st["on_time"] == 100, st
assert denied("new_ask_code", rkt)
as_user(ana)
assert ok(call("new_ask_code", rkt))["code"] != code
bad(call("ask_page", code), "the old link stops working")
nr = call("get_requests", nova)
assert len(nr["requests"]) == 8 and nr["stats"]["shipped"] == 1 and nr["stats"]["overdue"] == 1, nr["stats"]
assert ok(call("ask_page", "NOVA4ASK"))["crew"]["id"] == nova
assert call("get_deck", nova)["requests"]["late"] == 1

# ---------------------------------------------------------------------------------- import + export
items = [{"title": "Login page", "type": "Story", "status": "done", "priority": 1, "points": 4, "labels": ["auth"],
          "assignee": "bob@example.com", "epic": "Accounts", "created": "2026-05-01T10:00:00Z", "started": "2026-05-02T10:00:00Z",
          "done_at": "2026-05-05", "source": "jira:OLD-1", "url": "https://acme.atlassian.net/browse/OLD-1",
          "comments": [{"who": "Zed", "text": "Ship it", "created": "2026-05-04"}]},
         {"title": "Crash on save", "type": "Bug", "status": "doing", "assignee": "Nobody Known", "source": "jira:OLD-2", "epic": "accounts"},
         {"title": "x"}, "junk",
         {"title": "Future thing", "status": "limbo", "created": "2999-01-01", "source": "jira:OLD-3", "points": 100}]
res = ok(call("import_cards", rkt, items, {"from": "Jira"}))
assert res["created"] == 3 and res["invalid"] == 2 and res["epics_created"] == 1 and res["unmatched"] == ["Nobody Known"] and res["comments"] == 1, res
again = ok(call("import_cards", rkt, items, {"from": "Jira"}))
assert again["created"] == 0 and again["duplicates"] == 3, "importing twice skips what is there"
login = [c for c in T.cards.search(team=team_row) if c["source"] == "jira:OLD-1"][0]
assert login["points"] == 3 and login["type"] == "story" and login["status"] == "done" and login["done_at"].date() == dt.date(2026, 5, 5)
assert login["assignee_user"] == bob and login["epic"]["title"] == "Accounts" and login["links"][0]["url"].endswith("OLD-1")
assert login["started"] is not None and 2.5 < M["Metrics"].cycle_days(login) < 2.7
crash = [c for c in T.cards.search(team=team_row) if c["source"] == "jira:OLD-2"][0]
assert crash["epic"] == login["epic"] and "Assignee in Jira: Nobody Known" in crash["body"] and crash["type"] == "bug"
fut = [c for c in T.cards.search(team=team_row) if c["source"] == "jira:OLD-3"][0]
assert fut["status"] == "backlog" and fut["created"] <= M["common"].now() and fut["points"] == 21
assert any(e["kind"] == "comment" and "Zed: Ship it" in e["text"] for e in T.events.search(card=login))
bad(call("import_cards", rkt, [], {}))
bad(call("import_cards", rkt, [{"title": "abc"}] * 251))
bad(call("import_cards", nova, items), "not into the shared demo")
as_user(admin)
assert denied("import_cards", rkt, items) and denied("export_crew", rkt)
as_user(ana)
ex = ok(call("export_crew", rkt))["export"]
assert ex["format"] == "autoagile-export" and ex["crew"]["key"] == "RKT" and len(ex["cards"]) == len(T.cards.search(team=team_row))
assert any(c["comments"] for c in ex["cards"]) and ex["requests"] and ex["crew"]["columns"]
nx = ok(call("export_crew", nova))["export"]
assert len(nx["cards"]) > 80 and any(c["column"] == "Test" for c in nx["cards"])
fresh = ok(call("create_crew", "Round Trip", "RTP"))["crew"]["id"]
keys = ("title", "body", "type", "status", "priority", "points", "gates", "acceptance", "labels", "epic", "created", "started",
        "review_at", "done_at")
rt = [dict({k: c[k] for k in keys}, source="autoagile:" + c["key"]) for c in nx["cards"]]
for i in range(0, len(rt), 250):
    ok(call("import_cards", fresh, rt[i:i + 250], {"from": "AutoAgile"}))
fresh_row = T.teams.get_by_id(fresh)
assert len(T.cards.search(team=fresh_row)) == len(nx["cards"]) and len(T.epics.search(team=fresh_row)) >= 3
done_n = len([c for c in nx["cards"] if c["status"] == "done"])
assert call("get_crew", fresh)["maturity"]["next"]["checks"][0]["value"] == done_n, "imported history counts for the level checks"
ok(call("delete_crew", fresh, "RTP"))

# ---------------------------------------------------------------------------------- reports
rp = call("get_reports", nova)
assert len(rp["cards"]) > 80 and rp["epics"] and rp["sprints"] and rp["velocity"] and rp["crew"]["key"] == "NOVA"
assert any(c["col"] == "Test" for c in rp["cards"]) and any(c["a"] for c in rp["cards"])
assert call("get_reports", rkt)["crew"]["key"] == "RKT"
as_user(admin)
assert denied("get_reports", rkt)
as_user(ana)

# ---------------------------------------------------------------------------------- members leaving, deleting
as_user(ana)
bad(call("remove_member", rkt, ana.get_id()))
ok(call("make_owner", rkt, bob.get_id()))
assert call("get_crew", rkt)["crew"]["role"] == "member"
ok(call("leave_crew", rkt))
assert denied("get_board", rkt)
as_user(bob)
bad(call("delete_crew", rkt, "NOPE"))
ok(call("delete_card", c1))
ok(call("delete_crew", rkt, "rkt"))
assert C_row(T.teams, rkt) is None

# ---------------------------------------------------------------------------------- New Dawn: flow, brake, GitHub, MCP, ship log, pack
import hashlib  # noqa: E402
import hmac  # noqa: E402
as_user(ana)
nd = ok(call("create_crew", "Dawn", "DWN"))["crew"]["id"]
ok(call("save_trust", nd, {"quality": False}))   # these cards are only titles
nd_row = T.teams.get_by_id(nd)
r = ok(call("create_agent", nd, "Dusk", "Claude Code", 2))
tok, dusk = r["token"], T.agents.get_by_id(r["agent"]["id"])
GOOD = {"scope": 0, "clarity": 0, "novelty": 0, "deps": 0, "risk": 0, "verify": 1}


def ready_card(title):
    c = ok(call("quick_add", nd, title))["card"]
    ok(call("estimate_card", c["id"], GOOD))
    ok(call("move_card", c["id"], "ready"))
    return T.cards.get_by_id(c["id"])


d1, d2, d3 = ready_card("First thing"), ready_card("Second thing"), ready_card("Third thing")
G = M["Gates"]
assert G.review_weight(GOOD)["level"] == "light" and G.review_weight(dict(GOOD, risk=3))["level"] == "heavy" and G.review_weight({}) is None
AG = M["Agents"]
ok(AG.agent_op(dusk, "claim", {"key": "DWN-1"}))
ok(AG.agent_op(dusk, "submit", {"key": "DWN-1", "summary": "All done and tested"}))
ok(call("update_crew", nd, {"wip": {"ready": 8, "doing": 4, "review": 1}}))
assert AG.agent_op(dusk, "next")["card"]["key"] == "DWN-2", "the brake is off by default"
ok(call("set_brake", nd, True))
nx = AG.agent_op(dusk, "next")
assert nx["card"] is None and nx["brake"], nx
assert AG.agent_op(dusk, "claim", {"key": "DWN-2"})["status"] == 409 and d2["status"] == "ready"
fl = call("get_flow", nd, 30)["flow"]
assert fl["diagnosis"]["stage"] == "review" and fl["brake"]["holding"] and fl["line"][-1]["review"] == 1, fl["diagnosis"]
ok(call("set_brake", nd, False))
one = T.cards.get(team=nd_row, number=1)
ok(call("review_take", one.get_id(), True))
assert call("get_review", nd)["packets"][0]["reviewer"]["me"], "I'm reviewing this"
code = call("get_crew", nd)["crew"]["join_code"]
as_user(bob)
assert denied("review_take", one.get_id(), True)
ok(call("join_crew", code))
bad(call("review_take", one.get_id(), True))
ok(call("review_take", one.get_id(), False))   # letting go of someone else's note changes nothing
assert call("get_review", nd)["packets"][0]["reviewer"] == {"name": call("get_review", nd)["packets"][0]["reviewer"]["name"], "me": False}
ok(call("leave_crew", nd))
as_user(ana)
ok(call("review_take", one.get_id(), False))
assert call("get_review", nd)["packets"][0]["reviewer"] is None
ok(AG.agent_op(dusk, "claim", {"key": "DWN-2"}))
bad(call("take_back", d3.get_id()))
ok(call("take_back", d2.get_id()))
assert d2["status"] == "ready" and d2["assignee_agent"] is None
as_user(bob)
for f, a in (("get_flow", ()), ("set_brake", (True,)), ("get_github", ()), ("github_connect", ()), ("get_shiplog", ()), ("pack_status", ()), ("pack_checkout", ())):
    assert denied(f, nd, *a), f
as_user(ana)

gh = ok(call("github_connect", nd))
secret, hook = gh["secret"], gh["github"]["path"].split("/")[-1]
assert "secret" not in call("get_github", nd)
req = anvil.server.request
n_del = [0]


def deliver(event, data, sign=secret, hook=hook, did=None):
    n_del[0] += 1
    req.method, req.body = "POST", json.dumps(data)
    req.headers = {"Content-Type": "application/json", "X-GitHub-Event": event, "X-GitHub-Delivery": did or "d%d" % n_del[0]}
    if sign:
        req.headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(sign.encode(), req.body.encode(), hashlib.sha256).hexdigest()
    return anvil.server.ENDPOINTS["/github/:hook"](hook=hook)


def pull(title, action="closed", merged=True, by=(2, "User"), author=1, base="main", body="", n=7):
    return {"action": action, "repository": {"name": "app", "default_branch": "main"}, "pull_request": {
        "number": n, "title": title, "body": body, "html_url": "https://github.com/x/app/pull/%d" % n, "head": {"ref": "work"}, "base": {"ref": base},
        "merged": merged, "user": {"id": author, "login": "opener"}, "merged_by": {"id": by[0], "login": "rev", "type": by[1]} if merged else None}}


assert deliver("ping", {}, sign=None).status == 401 and deliver("ping", {}, sign="wrong").status == 401
assert deliver("ping", {}, hook="nope").status == 404 and deliver("ping", {}).status == 200
assert deliver("pull_request", pull("DWN-1 first", "opened", False)).status == 200
assert d1["links"][-1]["url"].endswith("/pull/7") and d1["status"] == "review"
deliver("pull_request", pull("DWN-1", by=(9, "Bot")))
assert d1["status"] == "review", "a bot's merge approves nothing"
deliver("pull_request", pull("DWN-1", by=(1, "User")))
assert d1["status"] == "review", "an agent's card isn't approved by the account that opened the pull request"
deliver("pull_request", pull("DWN-1", base="dev"))
assert d1["status"] == "review", "only the main branch counts"
ok(call("move_card", d2.get_id(), "review"))
x = deliver("pull_request", pull("XDWN-3 mentions", body="Closes DWN-1, DWN-2. See also DWN-3"), did="same")
assert d1["status"] == "done" and d2["status"] == "done" and d3["status"] == "ready", x.body
assert deliver("pull_request", pull("DWN-3"), did="same").body.find("Already") > 0
ok(call("github_disconnect", nd))
assert deliver("ping", {}).status == 404


def mcp(method, params=None, rid=1, token=tok, headers=None, verb="POST"):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        msg["id"] = rid
    req.method, req.body = verb, json.dumps(msg)
    req.headers = dict({"Content-Type": "application/json"}, **(headers or {}))
    if token:
        req.headers["Authorization"] = "Bearer " + token
    r = anvil.server.ENDPOINTS["/mcp"]()
    return r.status, json.loads(r.body) if r.body else None


assert mcp("tools/list", token=None)[0] == 401 and mcp("tools/list", verb="GET")[0] == 405
assert mcp("tools/list", headers={"Origin": "https://evil.example"})[0] == 403
assert mcp("initialize", {"protocolVersion": "2025-06-18"})[1]["result"]["protocolVersion"] == "2025-06-18"
assert mcp("notifications/initialized", rid=None) == (202, None)
tools = mcp("tools/list")[1]["result"]["tools"]
assert {x["name"] for x in tools} == set(AG.OPS)
r = mcp("tools/call", {"name": "claim", "arguments": {"key": "DWN-3"}})[1]["result"]
assert not r["isError"] and r["content"][0]["text"].startswith("# DWN-3") and d3["status"] == "doing"
r = mcp("tools/call", {"name": "claim", "arguments": {"key": "DWN-1"}})[1]["result"]
assert r["isError"] and "Done" in r["content"][0]["text"]
assert mcp("tools/call", {"name": "approve"})[1]["error"]["code"] == -32602
meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}
hd = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"}
assert "2026-07-28" in mcp("server/discover", meta, headers=hd)[1]["result"]["supportedVersions"]
assert mcp("tools/list", meta, headers=hd)[1]["error"]["code"] == -32020
old = {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}}
st, r = mcp("tools/list", old, headers={"MCP-Protocol-Version": "1900-01-01"})
assert st == 400 and r["error"]["code"] == -32022

sl = call("get_shiplog", nd)
wk0 = sl["weeks"][0]["week"]
assert len(sl["weeks"][0]["lines"]) == 2
bad(call("publish_week", nd, wk0, "", [{"key": "DWN-3", "text": "Not finished"}]))
lg = ok(call("publish_week", nd, wk0, "A <good> week", [{"key": "DWN-1", "text": "You can now do the first thing"}]))["log"]
as_user(None)
pub = ok(call("public_shiplog", lg["code"]))
assert "DWN" not in json.dumps(pub["weeks"]) and pub["weeks"][0]["lines"][0]["text"].startswith("You can")
rss = anvil.server.ENDPOINTS["/shiplog/:code"](code=lg["code"])
assert rss.status == 200 and "<good>" not in rss.body
import xml.dom.minidom  # noqa: E402
xml.dom.minidom.parseString(rss.body)

# the pack: locked per crew once a key is set, opened by a session made for that crew
anvil.secrets.SECRETS["stripe_secret_key"] = "sk_test_abc"
bad(call("public_shiplog", lg["code"]))
as_user(ana)
assert call("pack_status", nd)["on"] is False and call("get_flow", nd, 60)["flow"]["days"] == 7
assert bad(call("publish_week", nd, wk0, "", [{"key": "DWN-1", "text": "x"}]))["pack"]
HTTP.REPLIES["https://api.stripe.com/"] = {"id": "cs_test_dawn1", "url": "https://checkout.stripe.com/x"}
ok(call("pack_checkout", nd))
assert call("pack_status", nd)["on"] is False, "starting a checkout unlocks nothing"
T.lifetime_purchases.add_row(user=ana, email="ana@example.com", status="paid", amount=4900, currency="USD", session="cs_test_dawn1",
                             payment_intent="pi_1", created=now, updated=now, note=None)
other = ok(call("create_crew", "Dusk", "DSK"))["crew"]["id"]
assert call("pack_status", nd)["on"] and not call("pack_status", other)["on"], "one pack, one crew"
ok(call("delete_crew", other, "DSK"))
assert call("get_flow", nd, 60)["flow"]["days"] == 60
del anvil.secrets.SECRETS["stripe_secret_key"]
ok(call("delete_crew", nd, "DWN"))
assert not [r for r in T.app_settings.search() if nd in r["key"] or r["value"] == nd and not r["key"].startswith("pack_session")], "a deleted crew leaves no links behind"

# ---------------------------------------------------------------------------------- New Dawn, round 2: receipts, limits, compare, morning, demo, Prepsto
TR, RC, CO, QU, PA = M["Trust"], M["Receipts"], M["Compare"], M["Quality"], M["Paths"]
assert PA.overlaps(["src/api/**"], ["src/api/users.py"]) == ["src/api/users.py"] and not PA.overlaps(["src/api/*.py"], ["src/api/x/users.py"])
assert PA.overlaps(["src/**/*.css"], ["src/ui/"]) and PA.overlaps(["docs"], ["docs/a.md"]) and not PA.overlaps(["docs/a.md"], ["docs/b.md"])
q1 = QU.check({"title": "Make it better", "body": "Improve the page", "acceptance": [{"text": "Works as described"}]})
assert not q1["ok"] and [r["id"] for r in q1["rules"] if not r["ok"]] == ["why", "test", "vague"], q1
STORY = {"body": "Members can mute a noisy channel for 24 hours. The mute ends by itself after 24 hours.", "acceptance": [{"text": "A muted channel sends nothing for 24 hours"}]}
assert QU.check(dict(STORY, title="Mute a noisy channel"))["ok"]
sug = QU.check(dict(STORY, title="Mute a channel", acceptance=[]))["suggestion"]
assert sug.startswith("Check: ") and sug[7:] in STORY["body"], "the suggestion is the card's own sentence"

as_user(ana)
tr = ok(call("create_crew", "Trusty", "TRU"))["crew"]["id"]
tr_row = T.teams.get_by_id(tr)
assert call("get_trust", tr)["settings"] == {"quality": True, "tags": ["human-only"], "budget": None}, "new crews start with the gate on"
ok(call("update_crew", tr, {"wip": {"ready": 20, "doing": 20, "review": 20}}))
r = ok(call("create_agent", tr, "Ada bot", "Claude Code", 5))
adatok, ada = r["token"], T.agents.get_by_id(r["agent"]["id"])
r = ok(call("create_agent", tr, "Bix bot", "Codex", 5))
bixtok, bix = r["token"], T.agents.get_by_id(r["agent"]["id"])


def story(title, **kw):
    c = ok(call("quick_add", tr, title))["card"]
    ok(call("update_card", c["id"], dict(STORY, **kw)))
    ok(call("estimate_card", c["id"], GOOD))
    ok(call("move_card", c["id"], "ready"))
    return T.cards.get_by_id(c["id"])


def http(op, data, token=None):
    req.method, req.body = "POST", json.dumps(data)
    req.headers = {"Content-Type": "application/json", "Authorization": "Bearer " + (token or adatok)}
    r = anvil.server.ENDPOINTS["/agent/" + op]()
    return r.status, json.loads(r.body)


# --- human-only: refused on every route an agent has, by tag and by lane
ARGS = {"claim": {}, "log": {"text": "hello", "cost_usd": 1}, "check": {"index": 0}, "submit": {"summary": "All done and tested"}, "release": {"reason": "x"}, "files": {"files": ["a.py"]}, "card": {}}
assert set(ARGS) | {"whoami", "next", "cards", "propose"} == set(AG.OPS), "a new agent route needs a human-only test here"
secret_card = story("Rotate the payment keys", labels=["Human only"])
lane = ok(call("save_columns", tr, [{"id": "ready", "name": "Ready", "stage": "ready"}, {"id": "desk", "name": "At a desk", "stage": "ready"}, {"id": "doing", "name": "Doing", "stage": "doing"},
                                    {"id": "review", "name": "Review", "stage": "review"}, {"id": "done", "name": "Done", "stage": "done"}]))
ok(call("save_trust", tr, {"human_columns": ["desk"]}))
bad(call("save_trust", tr, {"human_columns": ["desk", "ready"]}))
cols = call("get_crew", tr)["crew"]["columns"]
ok(call("save_columns", tr, [{k: x[k] for k in ("id", "name", "stage")} for x in cols]))
assert [x["id"] for x in tr_row["columns"] if x.get("human")] == ["desk"], "saving the board keeps the people-only lanes"
lane_card = story("Call the bank about fees")
ok(call("move_card", lane_card.get_id(), "desk"))
for hc in (secret_card, lane_card):
    key = "TRU-%d" % hc["number"]
    for held in (False, True):
        hc["assignee_agent"] = ada if held else None    # even if a row said the agent holds it
        n_ev = len(T.events.search(card=hc))
        for op, extra in ARGS.items():
            st, r = http(op, dict(extra, key=key))
            assert st == 403 and r["code"] == "human_only", (op, st, r)
            req.method = "POST"
            r = mcp("tools/call", {"name": op, "arguments": dict(extra, key=key)}, token=adatok)[1]["result"]
            assert r["isError"] and "people only" in r["content"][0]["text"], (op, r)
            r = call("agent_console", ada.get_id(), "%s %s 0 word" % (op, key))["result"]
            assert not r["ok"], (op, r)
        assert hc["status"] == "ready" and len(T.events.search(card=hc)) == n_ev and not hc["guard"], "nothing changed"
    hc["assignee_agent"] = None
st, r = http("cards", {"status": "ready"})
assert r["cards"] == [] and r["people_only"] == 2
st, r = http("next", {})
assert r["card"] is None and r["skipped"] == {"human_only": 2}, r
bad(call("update_card", secret_card.get_id(), {"assignee": {"kind": "agent", "id": ada.get_id()}}))
bad(call("quick_add", tr, "Sneaky card @adabot #human-only"))

# --- the quality gate
vague = ok(call("quick_add", tr, "Improve stuff"))["card"]
ok(call("estimate_card", vague["id"], GOOD))
ok(call("move_card", vague["id"], "ready"))
st, r = http("claim", {"key": vague["key"]})
assert st == 409 and r["code"] == "quality" and len(r["missing"]) >= 3, r
assert http("next", {})[1]["skipped"].get("unclear") == 1
bad(call("set_card_guard", vague["id"], {"override": "ok"}))
ok(call("set_card_guard", vague["id"], {"override": "It's a trial card, see the call notes"}))
assert http("claim", {"key": vague["key"]})[0] == 200
assert http("release", {"key": vague["key"], "reason": "trial over"})[0] == 200
ok(call("delete_card", vague["id"]))
lv = T.teams.get(key="RKT") or tr_row
assert T.app_settings.get(key="trust:" + lv.get_id()) is not None or not TR.settings(lv)["quality"], "off where nobody switched it on"

# --- planned files and the collision warning
k1, k2 = story("Mute a noisy channel"), story("Pin a message up top")
r = http("claim", {"key": "TRU-%d" % k1["number"], "files": ["src/chat/**"]})[1]
assert r["ok"] and r["collisions"] == [] and k1["guard"]["files"] == ["src/chat/**"]
r = http("claim", {"key": "TRU-%d" % k2["number"], "files": ["src/chat/pin.py"]}, bixtok)[1]
assert r["ok"] and r["collisions"][0]["card"]["who"] == "Ada bot" and "Same files" in r["warning"], r
assert len(T.events.search(card=k1, kind="collision")) == 1 and len(T.events.search(card=k2, kind="collision")) == 1
assert http("files", {"key": "TRU-%d" % k2["number"], "files": "nope" * 60}, bixtok)[0] == 400
assert http("files", {"key": "TRU-%d" % k1["number"], "files": ["x"]}, bixtok)[0] == 403, "only the holder plans files"
assert http("files", {"key": "TRU-%d" % k2["number"], "files": ["docs/pin.md"]}, bixtok)[1]["collisions"] == []
assert len(call("get_trust", tr)["collisions"]) == 0
ok(call("save_trust", tr, {"tags": "payments, legal"}))
assert call("get_trust", tr)["settings"]["tags"] == ["human-only", "payments", "legal"]

# --- budgets: agents stop, people don't
K1 = "TRU-%d" % k1["number"]
ok(call("set_card_guard", k1.get_id(), {"budget": "2.50"}))
for no in (-1, "x", 99999, 0):
    bad(call("set_card_guard", k1.get_id(), {"budget": no}))
r = http("log", {"key": K1, "text": "Halfway", "cost_usd": 1.2})[1]
assert r["budget"] == {"cap_usd": 2.5, "reported_usd": 1.2, "left_usd": 1.3, "reached": False} and "warning" not in r
assert http("log", {"key": K1, "cost_usd": True})[0] == 400 and http("log", {"key": K1, "text": "x", "cost_usd": 3}, bixtok)[0] == 409
assert "higher number stays" in http("log", {"key": K1, "cost_usd": 0.5})[1]["note"]
r = http("log", {"key": K1, "cost_usd": 2.6})[1]
assert r["budget"]["reached"] and "can't end your process" in r["warning"]
for op, extra in (("check", {"index": 0}), ("files", {"files": ["a.py"]})):
    st, r = http(op, dict(extra, key=K1))
    assert st == 409 and r["code"] == "over_budget", (op, r)
assert http("next", {})[1]["over_budget"] and len(T.events.search(card=k1, kind="budget")) == 2
free = story("Another good story here")
assert http("claim", {"key": "TRU-%d" % free["number"]})[1]["code"] == "over_budget"
ok(call("update_card", k1.get_id(), {"acceptance": [{"text": "A muted channel sends nothing for 24 hours", "done": True}]}))
ok(call("set_card_guard", k1.get_id(), {"budget": None}))
ok(call("save_trust", tr, {"budget": 2}))
assert TR.budget(tr_row, k1)["reached"], "the crew's usual cap counts when the card has none"
ok(call("save_trust", tr, {"budget": ""}))

# --- receipts: sources, nothing guessed, no reviewer from the agent, closed once a person decided
old_style = http("submit", {"key": "TRU-%d" % k2["number"], "summary": "Pinning works, see the branch"}, bixtok)[1]
assert old_style["ok"] and [x["source"] for x in old_style["receipt"]] == ["none"] * 4 and old_style["not_reported"] == ["files changed", "tests", "cost"], old_style
for no in ({"files": 5}, {"tests": "all green"}, {"tests": {"passed": -1}}, {"cost_usd": "lots"}, {"files": ["a%d" % i for i in range(301)]}):
    assert http("submit", dict(no, key=K1, summary="All done and tested"))[0] == 400, no
assert k1["status"] == "doing"
gh = ok(call("github_connect", tr))
secret, hook = gh["secret"], gh["github"]["path"].split("/")[-1]
REPO = {"name": "app", "full_name": "x/app", "default_branch": "main"}


def gh_send(event, data):
    x = deliver(event, dict(data, repository=REPO), sign=secret, hook=hook)
    assert x.status == 200, x.body
    return json.loads(x.body)["message"]


gh_send("push", {"ref": "refs/heads/mute-work", "after": "s1", "commits": [{"id": "1", "distinct": True, "message": "a", "added": ["src/chat/mute.py"], "modified": ["src/chat/box.js"], "removed": []},
        {"id": "2", "distinct": False, "message": "old", "added": ["other.py"]}, {"id": "3", "message": "Merge branch 'main'", "modified": ["lots.py"]}]})
assert "ignored" in gh_send("push", {"ref": "refs/heads/main", "after": "s0", "commits": [{"added": ["m.py"]}]})
PR = {"number": 31, "title": K1 + " mute", "html_url": "https://github.com/x/app/pull/31", "head": {"ref": "mute-work", "sha": "s1"}, "base": {"ref": "main"}, "changed_files": 3, "additions": 50,
      "deletions": 4, "user": {"id": 1, "login": "bot"}}
gh_send("pull_request", {"action": "opened", "pull_request": PR})
assert k1["pulls"][0]["files"] == ["src/chat/mute.py", "src/chat/box.js"] and k1["pulls"][0]["files_n"] == 3
gh_send("check_suite", {"action": "completed", "check_suite": {"head_branch": "mute-work", "head_sha": "s1", "conclusion": "failure", "app": {"name": "CI"}}})
r = http("submit", {"key": K1, "summary": "Muting works now", "files": ["src/chat/mute.py"], "tests": {"command": "pytest", "passed": 9, "failed": 0}, "cost_usd": 2.7, "model": "m-1",
                    "reviewer": "Ada bot", "reviewed_by": "Ana", "outcome": "approved"})[1]
rec = call("get_receipts", k1.get_id())["receipts"][0]
L = {(x["id"], x["source"]): x for x in rec["lines"]}
assert L[("files", "agent")]["text"] == "1 file" and "3 files" in L[("files", "github")]["text"] and "GitHub counts 3" in L[("files", "github")]["warn"], rec
assert "9 passed" in L[("tests", "agent")]["text"] and "checks failed" in L[("tests", "github")]["warn"] and L[("cost", "agent")]["text"] == "$2.70 with m-1"
assert L[("review", "none")]["text"] == "Nobody yet" and rec["outcome"] == "waiting", "an agent can't write the reviewer"
gh_send("pull_request", {"action": "synchronize", "pull_request": dict(PR, head={"ref": "mute-work", "sha": "s2"}, changed_files=4)})
rec = call("get_receipts", k1.get_id())["receipts"][0]
assert not [x for x in rec["lines"] if x["id"] == "tests" and x["source"] == "github"], "checks of an older commit don't count"
gh_send("check_suite", {"action": "completed", "check_suite": {"head_branch": "mute-work", "head_sha": "s2", "conclusion": "success", "app": {"name": "CI"}}})
gh_send("pull_request_review", {"action": "submitted", "pull_request": dict(PR, head={"ref": "mute-work", "sha": "s2"}), "review": {"state": "approved", "user": {"login": "robo[bot]", "type": "Bot"}}})
gh_send("pull_request_review", {"action": "submitted", "pull_request": dict(PR, head={"ref": "mute-work", "sha": "s2"}), "review": {"state": "approved", "user": {"login": "kim", "type": "User"}}})
assert [x["text"] for x in call("get_receipts", k1.get_id())["receipts"][0]["lines"] if x["id"] == "review"] == ["kim approved the pull request"]
ok(call("review_card", k1.get_id(), "send_back", "The mute has to end by itself"))
assert T.receipts.get(card=k1)["outcome"] == "sent_back" and T.receipts.get(card=k1)["reviewer"]["name"] == "Ana"
assert http("submit", {"key": K1, "summary": "Fixed the expiry too", "cost_usd": 3.1})[0] == 200
ok(call("review_card", k1.get_id(), "approve"))
first = [r for r in T.receipts.search(card=k1) if r["outcome"] == "approved"][0]
frozen = json.dumps([first["reported"], first["github"], first["reviewer"]], sort_keys=True)
for op, extra in ARGS.items():
    if op != "card":
        assert http(op, dict(extra, key=K1, cost_usd=99, reviewer="me"))[0] == 409, op
gh_send("pull_request_review", {"action": "submitted", "pull_request": PR, "review": {"state": "changes_requested", "user": {"login": "kim", "type": "User"}}})
assert k1["status"] == "done" and json.dumps([first["reported"], first["github"], first["reviewer"]], sort_keys=True) == frozen, "an approved receipt never changes"
w = RC.stats(tr_row)["crew"]
assert w["n"] == 2 and w["with_cost"] == 1 and w["cost"] == 3.1, w

# --- two attempts
base = story("Quiet hours for alerts", points=5)
ok(call("estimate_card", base.get_id(), GOOD))
bad(call("start_compare", base.get_id(), ada.get_id(), ada.get_id()))
bad(call("start_compare", secret_card.get_id(), ada.get_id(), bix.get_id()))
n_done = call("get_insights", tr)["done_total"]
tw = ok(call("start_compare", base.get_id(), ada.get_id(), bix.get_id()))
twin = M["Model"].card_by_key(tr_row, tw["other"])
assert twin["assignee_agent"] == bix and twin["points"] is None and base["assignee_agent"] == ada
for t_, k_, cost in ((adatok, tw["key"], 1.0), (bixtok, tw["other"], 2.0)):
    r = http("claim", {"key": k_, "files": ["src/alerts/**"]}, t_)[1]
    assert r["ok"] and r["collisions"] == [], "two attempts are meant to meet"
    assert http("submit", {"key": k_, "summary": "Attempt handed in", "cost_usd": cost}, t_)[0] == 200
bad(call("review_card", base.get_id(), "approve"))
bad(call("move_card", twin.get_id(), "done"))
v = ok(call("get_compare", tr, tw["key"]))
assert [s["agent"]["name"] for s in v["view"]["sides"]] == ["Ada bot", "Bix bot"] and all(s["can_pick"] for s in v["view"]["sides"]) and len(v["pairs"]) == 1
assert [x for x in call("get_morning", tr)["decisions"] if x["kind"] == "Pick one"]
pts = base["points"]
ok(call("pick_attempt", twin.get_id(), "Smaller change"))
assert twin["status"] == "done" and twin["points"] == pts and base["status"] == "closed"
bad(call("pick_attempt", base.get_id()))
assert call("get_insights", tr)["done_total"] == n_done + 1, "one story, counted once"
assert RC.stats(tr_row)["crew"]["not_picked"] == 1 and call("get_reports", tr)["attempts"]["lost_cost"] == 1.0
assert tw["key"] not in [x["k"] for x in call("get_reports", tr)["cards"]]
st, r = http("log", {"key": tw["key"], "text": "hi"})
assert st == 409 and r["code"] == "not_picked"
assert call("get_board", tr) and call("get_deck", tr) and call("get_standup", tr, 7) and call("get_flow", tr) and call("get_backlog", tr)
base2 = story("Mute alerts at night")
tw2 = ok(call("start_compare", base2.get_id(), ada.get_id(), bix.get_id()))
ok(call("cancel_compare", base2.get_id()))
assert M["Model"].card_by_key(tr_row, tw2["other"])["status"] == "closed" and not CO.info(base2)

# --- the morning page
m0 = ok(call("get_morning", tr))
assert not m0["first"] or m0["last"] is None
assert m0["spent"] and m0["handed"] and len(m0["done"]) >= 2
T.app_settings.get(key="morning:%s:%s" % (tr, ana.get_id()))["value"] = {"last": (now - dt.timedelta(hours=9)).isoformat(), "since": None}
m1 = ok(call("get_morning", tr))
assert m1["since"][:16] == (now - dt.timedelta(hours=9)).isoformat()[:16] and ok(call("get_morning", tr))["since"] == m1["since"], "a reload is the same visit"
bad(call("get_morning", tr, "yesterday"))

# --- Prepsto, against a stand-in: this test never reaches the network
KEYP = "psk_abcdefghij1234567890WXYZ"
TICK = {"id": "169-4096", "url": "https://prepsto.com/#t/169-4096", "kind": "bug", "status": "planned", "message": "The mute button is gone on my phone. Please bring it back.", "from": "Someone Private",
        "link": {"id": "l1", "name": "Website"}}
HTTP.REPLIES["https://prepsto.com/_/api/v1/me"] = {"ok": True, "user": {"name": "Ana"}, "key": {"scopes": ["read", "write"]}, "links": [{"id": "l1", "name": "Website"}]}
HTTP.REPLIES["https://prepsto.com/_/api/v1/tickets"] = lambda url, method, data: {"ok": True, "ticket": TICK} if "169-4096" in url else {"ok": True, "tickets": [TICK], "total": 1}
bad(call("prepsto_connect", tr, "hello"))
bad(call("prepsto_tickets", tr))
pc = ok(call("prepsto_connect", tr, KEYP))
got = ok(call("prepsto_tickets", tr))
bad(call("prepsto_tickets", tr, "planned", "other&status=all"))
bad(call("prepsto_story", tr, "../me"))
s1 = ok(call("prepsto_story", tr, "169-4096"))
assert ok(call("prepsto_story", tr, "169-4096"))["key"] == s1["key"], "one ticket, one card"
pcard = M["Model"].card_by_key(tr_row, s1["key"])
assert "Someone Private" not in json.dumps([got, pcard["body"], pcard["title"]]) and pcard["type"] == "bug"
bad(call("prepsto_close", pcard.get_id()))
ok(call("move_card", pcard.get_id(), "done"))
n_call = len(HTTP.CALLS)
ok(call("prepsto_close", pcard.get_id()))
bad(call("prepsto_close", pcard.get_id()))
assert len(HTTP.CALLS) == n_call + 1, "closed once, by one confirmed click"
seen = json.dumps([pc, got, call("get_prepsto", tr), call("get_crew", tr), call("export_crew", tr), call("get_card", tr, s1["key"])], default=str)
assert KEYP not in seen and "WXYZ" in seen, "the key never leaves the server"
as_user(bob)
for f, a in (("get_trust", ()), ("save_trust", ({"quality": False},)), ("get_compare", ()), ("get_morning", ()), ("get_prepsto", ()), ("prepsto_connect", (KEYP,)), ("prepsto_disconnect", ()),
             ("prepsto_tickets", ()), ("prepsto_story", ("169-4096",))):
    assert denied(f, tr, *a), f
for f, a in (("set_card_guard", ({"budget": 1},)), ("get_receipts", ()), ("pick_attempt", ()), ("cancel_compare", ()), ("start_compare", ("a", "b")), ("prepsto_close", ())):
    assert denied(f, pcard.get_id(), *a), f
bad(call("prepsto_connect", nova.get_id() if hasattr(nova, "get_id") else nova, KEYP)) if not denied("prepsto_connect", nova.get_id() if hasattr(nova, "get_id") else nova, KEYP) else None

# --- the public demo: a stranger sees the example crew, never what somebody typed into the sandbox
as_user(ana)
ok(call("quick_add", nova.get_id() if hasattr(nova, "get_id") else nova, "PRIVATE words typed into the sandbox"))
as_user(None)
pd = ok(call("public_demo"))
assert pd["example"] and pd["compare"] and len(pd["receipts"]) == 3 and len(pd["decisions"]) == 3 and "PRIVATE" not in json.dumps(pd) and "@" not in json.dumps(pd)
assert {"agent", "github"} <= {x["source"] for r in pd["receipts"] for x in r["lines"]}
as_user(ana)
ok(call("delete_agent", bix.get_id()))
assert [r for r in T.receipts.search(team=tr_row) if r["agent"] is None and r["agent_name"] == "Bix bot"]
ok(call("delete_crew", tr, "TRU"))
assert not [r for r in T.app_settings.search() if tr in r["key"] or r["value"] == tr], "a deleted crew leaves nothing behind"
assert not [r for r in T.receipts.search() if not r["is_demo"]]

# ---------------------------------------------------------------------------------- admin + demo removal
as_user(admin)
ov = call("admin_overview")
assert ov["crews"] == 0 and ov["cards"] > 100 and ov["agents"] == 4
cr = call("admin_crews")["crews"]
assert len(cr) == 2 and all(c["demo"] for c in cr)
bad(call("admin_delete_crew", cr[0]["id"]))
as_user(ana)
assert denied("admin_crews")
x = ok(call("create_crew", "Scratch", "SCR"))["crew"]
ok(call("quick_add", nova, "A real card in a demo crew"))
as_user(admin)
ok(call("admin_delete_crew", x["id"]))
ok(call("demo_remove"))
assert M["DemoData"].state() == "removed" and not T.teams.search() and not T.cards.search() and not T.events.search()
assert not T.users.search(is_demo=True)
as_user(ana)
assert call("my_crews")["crews"] == [], "removed demo data doesn't come back by itself"
as_user(admin)
ok(call("demo_load"))
ok(call("demo_load"))
assert len(T.teams.search()) == 2, "reloading replaces the demo instead of doubling it"
nova = T.teams.get(key="NOVA")
why = call("get_agents", nova.get_id())["lessons"]
assert 1 <= len(why) <= 6 and all(w["reason"] and not w["reason"].startswith("Sent back") and w["agent"] for w in why), why

# ---------------------------------------------------------------------------------- Privacy & Terms
if "legal_server" in M:
    as_user(ana)
    st = call("legal_state")
    assert st["signedIn"] and st["accepted_version"] is None
    ok(call("legal_accept", st["version"], "signup"))
    assert ana["legal_source"] == "signup" and call("legal_state")["accepted_version"] == st["version"]

# ---------------------------------------------------------------------------------- every callable is covered by a permission check
# A callable that changes data without require_user / a C.require_* check is a security hole. List the public ones here.
PUBLIC = {"log_client_error", "session_ping", "get_me", "submit_feedback", "legal_state", "legal_accept", "lifetime_status", "lifetime_confirm", "public_status", "public_shiplog", "public_demo"}
for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
    if name in PUBLIC:
        continue
    assert need, "%s is callable by anyone: add require_user=True (or list it in PUBLIC in test_server.py)" % name

print("ALL OK (%d server functions)" % len(anvil.server.CALLABLES))
