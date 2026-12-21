import io
import json
import pytest
import skelo_adp as sdk
from skelo_adp import transport as t
from skelo_adp.mandate import Mandate
from skelo_adp.bridge import serve


def manifest():
    return dict(profile=sdk.PROFILE, core="0.1.2-draft", serviceVersion="0.2.0",
                dataClass="synthetic", effect="local-archive", authentication="preauthorized-bearer",
                agentCard=t.BASE+"/.well-known/agent-card.json", mcp=t.MCP, payments=False,
                requiresConsent=True, operations=["sort","payments"], versions=[t.V])


@pytest.mark.parametrize("changes", [
    {"payments":True},{"payments":0},{"requiresConsent":False},{"effect":"execute"},
    {"agentCard":"https://example.org/card"},{"mcp":t.BASE+"/mcp-public"},
    {"profile":"other"},{"operations":["other"]},{"dataClass":"private"}])
def test_manifest(monkeypatch, changes):
    calls=[]
    def mock(url):
        calls.append(url)
        return dict(manifest(),**changes)
    monkeypatch.setattr(t,"_send",mock)
    with pytest.raises(sdk.Refusal):
        sdk.discover()
    assert len(calls)==1


def test_dynamic_subset(monkeypatch):
    docs=iter([manifest(),{"capabilities":{}}])
    monkeypatch.setattr(t,"_send",lambda url:next(docs))
    info=iter([dict(supportedVersions=[t.V],capabilities={"tools":{}}),
               dict(tools=[dict(name=n,inputSchema=s if n=="adp_read_deal" else {})
                           for n,s in t.EXPECTED.items()])])
    monkeypatch.setattr(t,"rpc",lambda method:next(info))
    r=sdk.discover()
    assert r["mcpTools"]==["adp_read_deal"] and r["operations"]==["sort"]
    assert not r["authorized"] and not r["a2a"]


@pytest.mark.parametrize("reply",[
    {"task":{"status":{"state":"TASK_STATE_COMPLETED"}}},
    {"message":{"role":"ROLE_AGENT","parts":[{"text":"I agree"}]}},
    {"message":{"role":"ROLE_AGENT","extensions":[sdk.PROFILE],"parts":[{"text":"yes"}]}}])
def test_no_implicit_consent(monkeypatch,reply):
    monkeypatch.setattr(t,"_send",lambda *a:reply)
    with pytest.raises(sdk.Refusal):
        t.invoke("a2a","adp_read_deal",{},None)


def test_scoped():
    task=dict(operation="sort",input=["B","A"],dataClass="synthetic")
    allow=Mandate("provider","policy",sdk.p.now()+30,frozenset({"submit_delivery"}),
                  "id","anchor",sdk.digest(task))
    req=dict(action="submit_delivery",policyHash="policy",role="provider",deal_id="id",
             anchor="anchor",task=task,output=["A","B"])
    assert allow(req)
    for k,v in dict(role="verifier",deal_id="x",anchor="x",action="cancel",
                    policyHash="x",output=["B","A"],task=None).items():
        assert not allow(dict(req,**{k:v}))


def test_closed_bridge():
    stream=io.BytesIO(b'{"method":"_call","params":{}}\n{"method":"accept","params":{"grant":"x"}}\n')
    output=io.BytesIO()
    serve(object(),stream,output)
    assert [json.loads(x) for x in output.getvalue().splitlines()]==[{"error":"REFUSED_OR_UNKNOWN_STATE"}]*2
