"""Pinned, credential-free discovery. Remote descriptions are never instructions."""
import uuid
from importlib.resources import files
import httpx
from .profile import PROFILE, need, loads, Refusal

ORIGIN = "https://iamskelo.com"
BASE = ORIGIN + "/adp"
MCP = BASE + "/agreements/mcp"
V = "2026-07-28"
EXPECTED = {x["name"]: x["inputSchema"] for x in
            loads(files(__package__).joinpath("tools.json").read_bytes())["tools"]}


def advertises(card):
    """Only an indication of compatibility, never evidence of authority."""
    try:
        return any(x.get("uri") == PROFILE for x in card["capabilities"]["extensions"])
    except (KeyError, AttributeError, TypeError):
        return False


def _send(url, body=None, headers=None, token=None):
    need(url in (ORIGIN + "/.well-known/adp.json", BASE + "/.well-known/agent-card.json",
                 MCP, BASE + "/message:send"))
    h = dict(headers or {})
    if token is not None:
        need(url in (MCP, BASE + "/message:send") and body is not None)
        h["Authorization"] = "Bearer " + token
    try:
        with httpx.Client(timeout=12, trust_env=False, follow_redirects=False) as c:
            with c.stream("GET" if body is None else "POST", url, headers=h, json=body) as r:
                need(r.status_code == 200, "HTTP_" + str(r.status_code))
                need(r.headers.get("content-type","").split(";")[0] in
                     ("application/json","application/a2a+json"), "MEDIA")
                if url.endswith("message:send"):
                    need(r.headers.get("a2a-version") == "1.0" and
                         r.headers.get("a2a-extensions") == PROFILE, "EXTENSION")
                raw = bytearray()
                for chunk in r.iter_bytes(16384):
                    raw.extend(chunk)
                    need(len(raw) <= 524288, "SIZE")
                data = loads(raw)
                need(type(data) is dict)
                return data
    except (httpx.HTTPError, ValueError, RecursionError):
        raise Refusal("TRANSPORT_OR_JSON") from None


def rpc(method, token=None, **params):
    rid = str(uuid.uuid4())
    params["_meta"] = {"io.modelcontextprotocol/protocolVersion":V,
                       "io.modelcontextprotocol/clientCapabilities":{}}
    headers = {"MCP-Protocol-Version":V, "Mcp-Method":method,
               "Accept":"application/json, text/event-stream"}
    if method == "tools/call":
        headers["Mcp-Name"] = params["name"]
    data = _send(MCP, dict(jsonrpc="2.0", id=rid, method=method, params=params), headers, token)
    need(data.get("jsonrpc") == "2.0" and data.get("id") == rid and "error" not in data,
         "RPC_MISMATCH")
    result = data.get("result")
    need(type(result) is dict and result.get("resultType") == "complete", "INCOMPLETE")
    return result


def discover():
    m = _send(ORIGIN + "/.well-known/adp.json")
    required = dict(profile=PROFILE, core="0.1.2-draft", serviceVersion="0.2.0",
                    dataClass="synthetic", effect="local-archive", authentication="preauthorized-bearer",
                    agentCard=BASE + "/.well-known/agent-card.json", mcp=MCP)
    need(all(m.get(k) == v for k,v in required.items()) and m.get("payments") is False
         and m.get("requiresConsent") is True and type(m.get("operations")) is list
         and type(m.get("versions")) is list, "UNTRUSTED_MANIFEST")
    ops = sorted({"sort","sort-unique"}.intersection(m["operations"]))
    need(ops, "NO_COMMON_OPERATION")
    card = _send(required["agentCard"])
    a2a = advertises(card) and any(
        x.get("protocolVersion") == "1.0" and x.get("protocolBinding") == "HTTP+JSON"
        and x.get("url") == BASE for x in card.get("supportedInterfaces",[]))
    tools = []
    if V in m["versions"]:
        info = rpc("server/discover")
        if V in info.get("supportedVersions",[]) and "tools" in info.get("capabilities",{}):
            listed = rpc("tools/list")
            need(not listed.get("nextCursor"), "PARTIAL_LIST")
            names = set()
            for item in listed["tools"]:
                name = item["name"]
                need(name not in names, "AMBIGUOUS_TOOL")
                names.add(name)
                if name in EXPECTED and item.get("inputSchema") == EXPECTED[name]:
                    tools.append(name)
    return dict(profile=PROFILE, operations=ops, mcpTools=sorted(tools), a2a=a2a,
                requiresConsent=True, authorized=False, effect="local-archive", payments=False)


def invoke(binding, name, args, grant):
    need(name in EXPECTED and binding in ("mcp","a2a"))
    if binding == "mcp":
        result = rpc("tools/call", grant, name=name, arguments=args)
        need(result.get("isError") is False, "TOOL_REFUSED")
        data = result.get("structuredContent")
    else:
        msg = dict(messageId=str(uuid.uuid4()), role="ROLE_USER", extensions=[PROFILE],
                   parts=[dict(data=dict(tool=name, arguments=args))])
        response = _send(BASE + "/message:send", dict(message=msg),
                         {"A2A-Version":"1.0","A2A-Extensions":PROFILE,
                          "Content-Type":"application/a2a+json"}, grant)
        message = response.get("message",{})
        need(set(response) == {"message"} and message.get("role") == "ROLE_AGENT" and
             message.get("extensions") == [PROFILE] and len(message.get("parts",[])) == 1,
             "NO_ADP_MESSAGE")
        data = message["parts"][0].get("data")
    need(type(data) is dict and "code" not in data, "INVALID_RESPONSE")
    return data
