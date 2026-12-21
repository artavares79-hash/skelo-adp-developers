import pytest
from skelo_adp.quickstart import request, self_test
from skelo_adp import Refusal


def test_local():
    assert self_test() == dict(mode="offline-synthetic", decisions=["ALLOWED","DENIED"],
                               wrongAnchorRejected=True, hostedDeal=False, authorized=False)


@pytest.mark.parametrize("role", ["requester","verifier","provider"])
def test_enroll(role):
    draft = request(role,"a2a","sort")
    assert draft["requestedRole"] == role and draft["authorized"] is False
    assert draft["requestedDealLimit"] == 1
    assert not set(draft).intersection({"grant","key","token","identity","email"})


@pytest.mark.parametrize("args", [("admin","mcp","sort"),("provider","http","sort"),
                                  ("provider","mcp","pay")])
def test_bad_request(args):
    with pytest.raises(Refusal):
        request(*args)
