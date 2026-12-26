"""Read-only check that SKELO ADP discovery documents are consistent and usable by agents. Run before/after every discovery change.
Usage: python tools/discovery_check.py   (needs `jsonschema`; exits 1 on any failure; fetches only public URLs with GET)"""
import json, sys, urllib.request
import jsonschema
UA = {"User-Agent": "adp-discovery-check/1.0 (+https://iamskelo.com/adp/)"}
fails = []
def get(u, headers=None):
    req = urllib.request.Request(u, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=25) as r: return r.status, dict(r.headers), r.read()
def check(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text); (None if ok else fails.append(text))
B = "https://iamskelo.com"
s, h, b = get(B + "/.well-known/adp.json"); adp = json.loads(b)
card_url, cat_url = adp["serverCard"], adp["aiCatalog"]
# server card: official schema, media type, CORS, ETag/304
s, h, b = get(card_url, {"Accept": "application/mcp-server-card+json"}); card = json.loads(b)
# the $schema URL named by the spec (static.modelcontextprotocol.io/schemas/v1/...) returned 404 on 2026-12-27, so the normative schema is read from the official extension repo
schema = json.loads(get("https://raw.githubusercontent.com/modelcontextprotocol/experimental-ext-server-card/main/schema.json")[2])
try: jsonschema.Draft202012Validator(schema).validate(card); ok = True
except Exception as e: ok = False; print(e)
check(ok, "server card valid against the official v1 schema")
check(h.get("Content-Type", "").startswith("application/mcp-server-card+json") and h.get("Access-Control-Allow-Origin") == "*" and "Etag" in h, "server card media type, CORS and ETag")
try: urllib.request.urlopen(urllib.request.Request(card_url, headers={**UA, "If-None-Match": h["Etag"]}), timeout=25); notmod = False
except urllib.error.HTTPError as e: notmod = e.code == 304
check(notmod, "conditional GET returns 304")
# card matches registry + live server/discover
reg = json.loads(get("https://registry.modelcontextprotocol.io/v0/servers?search=" + card["name"].split("/")[1])[2])["servers"]
mine = [x["server"] for x in reg if x["server"]["name"] == card["name"] and x["_meta"]["io.modelcontextprotocol.registry/official"]["status"] == "active"]
check(bool(mine) and mine[-1]["remotes"][0]["url"] == card["remotes"][0]["url"], "registry entry active and remote URL equals the card")
V = "2026-07-28"
req = urllib.request.Request(card["remotes"][0]["url"], data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": V, "io.modelcontextprotocol/clientCapabilities": {}}}}).encode(), headers={**UA, "Content-Type": "application/json", "MCP-Protocol-Version": V, "Mcp-Method": "server/discover", "Accept": "application/json, text/event-stream"})
live = json.loads(urllib.request.urlopen(req, timeout=25).read())["result"]
check(set(card["remotes"][0]["supportedProtocolVersions"]) <= set(live["supportedVersions"]), "card protocol versions are a subset of live server/discover")
# AI catalog
s, h, b = get(cat_url); cat = json.loads(b)
check(h.get("Content-Type", "").startswith("application/ai-catalog+json") and cat["specVersion"] == "0.9" and cat["entries"], "AI catalog media type, specVersion 0.9, entries")
ids = [e["identifier"] for e in cat["entries"]]; check(len(ids) == len(set(ids)) and all(i.startswith("urn:air:iamskelo.com:") for i in ids), "unique urn:air identifiers under our domain")
for e in cat["entries"]:
    try: st = get(e["url"])[0]
    except Exception: st = 0
    check(st == 200, f"entry resolves: {e['type']} -> {e['url']}")
    check(e["extensions"]["https://ai-catalog.org/extensions/policy-urls"]["termsOfServiceUrl"] == adp["servicePolicy"]["terms"], f"terms URL equals manifest ({e['identifier']})")
mcp_e = [e for e in cat["entries"] if e["type"] == "application/mcp-server-card+json"][0]; check(mcp_e["url"] == card_url and mcp_e["version"] == card["version"], "catalog MCP entry = card URL and version")
# terms, llms.txt, manifest consistency
terms = json.loads(get(adp["servicePolicy"]["termsJson"])[2]); check(terms["version"] == adp["servicePolicy"]["version"], "terms.json version equals manifest servicePolicy")
llms = get(B + "/llms.txt")[2].decode("utf-8"); check(all(u in llms for u in (card_url, cat_url, adp["servicePolicy"]["terms"], "mcp-public")), "llms.txt links card, catalog, terms and endpoint")
check(card["_meta"]["com.iamskelo/adp"]["termsSummary"] == terms["summary"]["en"], "card _meta terms summary equals terms.json")
print("RESULT:", "OK" if not fails else f"{len(fails)} failure(s)"); sys.exit(1 if fails else 0)
