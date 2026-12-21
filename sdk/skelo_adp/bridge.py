"""Local JSON-lines interface. Only the embedding host can configure the adapter."""
import json
from .profile import exact, loads, need

FIELDS = {"create":"task", "inspect":"deal_id anchor", "accept":"deal_id anchor",
          "deliver":"deal_id anchor items", "withdraw":"deal_id anchor",
          "review":"deal_id anchor", "export":"deal_id anchor"}


def serve(adapter, reader, writer):
    while True:
        line = reader.readline(524289)
        if not line:
            return
        if len(line) > 524288 or not line.endswith(b"\n"):
            return
        try:
            req = loads(line)
            exact(req, "method params")
            method = req["method"]
            need(method in FIELDS)
            exact(req["params"], FIELDS[method])
            result = getattr(adapter, method)(**req["params"])
            response = {"result": result}
        except Exception:
            response = {"error":"REFUSED_OR_UNKNOWN_STATE"}
        writer.write(json.dumps(response,ensure_ascii=True).encode("ascii")+b"\n")
        writer.flush()
