"""D1: raw protocol entities (environ / scope) stay hidden from the public API."""
from conftest import make_request


def test_raw_protocol_entities_are_hidden(proto):
    req, _ = make_request(proto, method="POST", body=b"x=1",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    public = {n for n in dir(req) if not n.startswith("_")}
    assert "environ" not in public
    assert "scope" not in public
    # but the data they carried is still reachable through the abstraction
    assert req.method == "POST"
    assert req.body == b"x=1"
