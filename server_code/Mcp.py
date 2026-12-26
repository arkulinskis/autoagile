"""MCP: the agent API as tools, for Claude Code, Codex, Cursor and any other Model Context Protocol client.

One address, <app>/_/api/mcp, and the agent's own token (Authorization: Bearer aa_...). Every tool runs Agents.agent_op as that
agent, so the rules are exactly those of the HTTP API: its crew only, WIP limits, the review brake, people-only work, budgets, and no way to reach Done.

Streamable HTTP with plain JSON replies, no sessions, no streams. Both eras of the protocol are served:
  2026-07-28        every request carries its version in _meta and in the headers; server/discover instead of a handshake
  up to 2025-11-25  initialize, notifications/initialized, then requests
Spec: https://modelcontextprotocol.io/specification/2026-07-28 (transports, versioning, server/discover, server/tools).
"""
import base64
import json

import anvil.server

from . import common as C
from . import Agents
from . import Model as M

MODERN = "2026-07-28"
LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26"]
VERSIONS = [MODERN] + LEGACY
META = "io.modelcontextprotocol/"
INFO = {"name": "autoagile", "title": "AutoAgile board", "version": "1.0.0"}
INSTRUCTIONS = ("Your crew's work board. Call next, read the whole brief, claim the card with the files you plan to touch, then work. Log at milestones and when unsure, with your cost so far if you know it, check "
                "criteria as they pass, and submit with a summary, the files you changed, the test result, the cost and the pull request link. Leave out what you don't know: the receipt then says not reported. A person approves in Review: "
                "you can't move cards to Done. If a card comes back, the reasons are in its brief under Review feedback.")

KEY = {"type": "string", "description": "The card's key, like NOVA-12."}
PLAN = {"type": "array", "items": {"type": "string"}, "maxItems": 30, "description": "Paths or patterns you plan to touch, like src/api/** or docs/setup.md."}
COST = {"type": "number", "minimum": 0, "description": "Your total cost on this card so far, in US dollars. Leave it out if you don't know it."}


def _tool(op, title, props=None, required=(), read=False, again=False):
    schema = {"type": "object", "properties": props or {}, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": op, "title": title, "description": Agents.DOCS[op], "inputSchema": schema,
            "annotations": {"readOnlyHint": read, "destructiveHint": False, "idempotentHint": read or again, "openWorldHint": False}}


TOOLS = [
    _tool("whoami", "Who am I", read=True),
    _tool("next", "Next card for me", read=True),
    _tool("cards", "List cards", {"status": {"type": "string", "enum": M.STATUSES, "description": "The column. Ready when left out."}}, read=True),
    _tool("card", "Read a card", {"key": KEY}, ["key"], read=True),
    _tool("claim", "Claim a card", {"key": KEY, "files": PLAN}, ["key"]),
    _tool("files", "Say which files I'll touch", {"key": KEY, "files": PLAN}, ["key", "files"], again=True),
    _tool("log", "Log progress", {"key": KEY, "text": {"type": "string", "description": "What happened, or what you are unsure about."}, "cost_usd": COST}, ["key"]),
    _tool("check", "Tick a criterion", {"key": KEY, "index": {"type": "integer", "minimum": 0, "description": "The criterion's number, from 0."},
                                        "done": {"type": "boolean", "description": "False unticks it."}}, ["key", "index"], again=True),
    _tool("submit", "Hand in for review", {
        "key": KEY, "summary": {"type": "string", "description": "What changed, for the person who reviews it."},
        "tested": {"type": "string", "description": "How you tested it."}, "risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "links": {"type": "array", "items": {"type": "object", "properties": {"label": {"type": "string"}, "url": {"type": "string"}}, "required": ["url"]}},
        "files": {"type": "array", "items": {"type": "string"}, "maxItems": 300, "description": "The paths you changed, from the root of the repository."},
        "tests": {"type": "object", "description": "The last full test run. Leave it out if you ran none.", "properties": {
            "command": {"type": "string"}, "passed": {"type": "integer", "minimum": 0}, "failed": {"type": "integer", "minimum": 0}, "skipped": {"type": "integer", "minimum": 0}}},
        "cost_usd": COST, "model": {"type": "string", "description": "The model you ran on."}},
        ["key", "summary"]),
    _tool("release", "Give a card back", {"key": KEY, "reason": {"type": "string"}}, ["key", "reason"]),
    _tool("propose", "Propose a card", {"title": {"type": "string"}, "body": {"type": "string"}, "type": {"type": "string", "enum": M.TYPES}}, ["title"]),
]
NAMES = {x["name"]: x for x in TOOLS}


def _error(rid, code, message, status=200, data=None):
    err = {"code": code, "message": message}
    if data:
        err["data"] = data
    return status, {"jsonrpc": "2.0", "id": rid, "error": err}


def call_tool(agent, name, args, base):
    r = Agents.agent_op(agent, name, args, base=base)
    r.pop("status", None)
    content = []
    card = r.get("card")
    if isinstance(card, dict) and card.get("brief"):
        content.append({"type": "text", "text": card["brief"]})
        r = dict(r, card={k: v for k, v in card.items() if k != "brief"})
    text = r.get("error") if not r.get("ok") else json.dumps(r, indent=1)
    return {"content": content + [{"type": "text", "text": text or "That didn't work."}], "isError": not r.get("ok")}


def _header_name(v):
    v = str(v or "")
    if v.startswith("=?base64?") and v.endswith("?="):
        try:
            return base64.b64decode(v[9:-2], validate=True).decode("utf-8")
        except ValueError:
            return None
    return v


def respond(agent, msg, headers, base):
    """One JSON-RPC message -> (HTTP status, reply dict or None)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _error(None, -32600, "Send one JSON-RPC 2.0 request per POST.", 400)
    method, rid = msg["method"], msg.get("id")
    if "id" not in msg:
        return 202, None      # a notification (notifications/initialized): nothing to do, nothing to say
    if isinstance(rid, bool) or not isinstance(rid, (str, int)):
        return _error(None, -32600, "id must be a string or a whole number.", 400)
    params = msg.get("params")
    params = {} if params is None else params
    if not isinstance(params, dict):
        return _error(rid, -32602, "params must be an object.", 400)
    meta = params.get("_meta")
    meta = meta if isinstance(meta, dict) else {}
    asked, header = meta.get(META + "protocolVersion"), headers.get("mcp-protocol-version")
    modern = asked is not None or header == MODERN
    if modern:
        if not header or header != asked:
            return _error(rid, -32020, "Header mismatch: MCP-Protocol-Version and _meta must name the same version.", 400)
        if asked != MODERN:
            return _error(rid, -32022, "Unsupported protocol version", 400, {"supported": VERSIONS, "requested": asked})
        if headers.get("mcp-method") != method:
            return _error(rid, -32020, "Header mismatch: Mcp-Method doesn't match the method in the body.", 400)
        if method == "tools/call" and _header_name(headers.get("mcp-name")) != params.get("name"):
            return _error(rid, -32020, "Header mismatch: Mcp-Name doesn't match the tool's name in the body.", 400)
    elif header and header not in VERSIONS:
        return _error(rid, -32022, "Unsupported protocol version", 400, {"supported": VERSIONS, "requested": header})

    def done(result, ttl=None):
        if modern:
            result = dict(result, resultType="complete", _meta={META + "serverInfo": INFO})
            if ttl:
                result.update(ttlMs=ttl, cacheScope="public")
        return 200, {"jsonrpc": "2.0", "id": rid, "result": result}
    if method == "server/discover" and modern:
        return done({"supportedVersions": VERSIONS, "capabilities": {"tools": {}}, "instructions": INSTRUCTIONS}, 3600000)
    if method == "initialize" and not modern:
        want = params.get("protocolVersion")
        return done({"protocolVersion": want if want in LEGACY else LEGACY[0], "capabilities": {"tools": {}}, "serverInfo": INFO,
                     "instructions": INSTRUCTIONS})
    if method == "ping" and not modern:
        return done({})
    if method == "tools/list":
        return done({"tools": TOOLS}, 300000)
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments")
        if not isinstance(name, str) or name not in NAMES:
            return _error(rid, -32602, "Unknown tool: %s" % C.text(name, 60))
        args = {} if args is None else args
        if not isinstance(args, dict):
            return _error(rid, -32602, "arguments must be an object.")
        return done(call_tool(agent, name, args, base))
    return _error(rid, -32601, "Method not found: %s" % C.text(method, 60), 404 if modern else 200)


def _origin_ok(headers):
    """Coding tools send no Origin. A browser does, and only this app's own pages may call from one."""
    origin = headers.get("origin")
    if not origin:
        return True
    own = []
    for f in (anvil.server.get_app_origin, anvil.server.get_api_origin):
        try:
            own.append("/".join((f() or "").split("/")[:3]))
        except Exception as e:
            print("MCP: no app address: %r" % (e,))
    return origin.rstrip("/") in own


@anvil.server.http_endpoint("/mcp", methods=["GET", "POST", "DELETE"])
def mcp_endpoint(**query):
    req = anvil.server.request
    headers = {str(k).lower(): v for k, v in (req.headers or {}).items()}

    def reply(status, data=None, extra=None):
        h = {"Content-Type": "application/json", "Cache-Control": "no-store"}
        h.update(extra or {})
        return anvil.server.HttpResponse(status, "" if data is None else json.dumps(data), headers=h)
    if not _origin_ok(headers):
        return reply(403, _error(None, -32600, "This origin may not call the MCP endpoint.")[1])
    if req.method != "POST":
        return reply(405, _error(None, -32600, "Send JSON-RPC with POST. This server has no streams or sessions.")[1], {"Allow": "POST"})
    auth = headers.get("authorization") or ""
    agent = Agents.agent_for_token(auth[7:].strip()) if auth.lower().startswith("bearer ") else None
    if agent is None:
        return reply(401, _error(None, -32600, "Send your agent token: Authorization: Bearer aa_...")[1], {"WWW-Authenticate": "Bearer"})
    raw = req.body
    raw = getattr(raw, "get_bytes")() if hasattr(raw, "get_bytes") else raw
    try:
        msg = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw or "")
    except ValueError:
        return reply(400, _error(None, -32700, "The body isn't valid JSON.")[1])
    status, data = respond(agent, msg, headers, Agents._api_base())
    return reply(status, data)
