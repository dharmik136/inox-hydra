"""
Send to LinkedIn: a changed scheduler shape is never an invented success.
=========================================================================

Cycle 5, Track C. The scheduler this product writes to is LinkedIn's private,
undocumented Voyager endpoint. It is the one path that reaches a creator's real
account, and the one the owner rehearses by hand because nothing else can.

Three of the four failures a rehearsal can hit were already honest: no saved
session (refused before the client runs, and the mock path is never a send), a
stale session (401 or 403 is returned as a refusal naming the re-sync), and a
refused write (any non-2xx is returned with LinkedIn's own reason). The fourth
was not.

A private endpoint can change the shape of a success, and LinkedIn's Voyager
APIs are known to answer 200 with an in-band error body rather than an HTTP
error. The old code treated ANY 200 or 201 as a send: it read the share id as
`value.urn or data.urn or ""` and returned status "success", mode "live", even
when that id was empty. The route then moved the row to scheduled and told the
creator "LinkedIn is holding this post" while nothing was confirmed. That is a
silent, invented success, the exact failure this product keeps removing.

The terms, asserted here rather than described: a 200 is a confirmed schedule
ONLY when it carries the share's urn. Anything else is reported as "unknown",
which the route already maps to an honest 504 ("it may or may not be holding
it, check LinkedIn before sending again") and which never moves the row. The
whole body is kept on the result so the real shape can be read from the send
record and the extraction calibrated after the owner's live rehearsal.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "studio", "backend")))

import linkedin_client as client_module  # noqa: E402

URN = "urn:li:fsd_profile:ACoAATEST123"


class FakeResp:
    """What requests.post returns: a status, a body, and .json()/.text."""

    def __init__(self, status_code, body):
        self.status_code = status_code
        self.text = json.dumps(body) if isinstance(body, (dict, list)) else str(body)

    def json(self):
        return json.loads(self.text)


def _ms():
    return int((datetime.now(timezone.utc) + timedelta(hours=6)).timestamp() * 1000)


@pytest.fixture
def live_sender(monkeypatch):
    """
    The client set up so the live Voyager path is reached: egress allowed, a
    session that does not look like a mock, a first profile, and a breaker that
    is not holding calls. requests.post is the only thing each test replaces.
    """
    monkeypatch.setenv("INOX_ALLOW_LINKEDIN_EGRESS", "1")
    monkeypatch.delenv("INOX_NO_EGRESS", raising=False)
    sender = client_module.linkedin_client
    monkeypatch.setattr(sender, "get_tokens", lambda: {"li_at": "AQEDAlive_shaped", "JSESSIONID": "ajax:1"})
    monkeypatch.setattr(client_module._accounts, "profile_refusal", lambda *a, **k: None)
    sender.circuit_breaker.reset()
    monkeypatch.setattr(sender.circuit_breaker, "can_execute", lambda: True)
    yield sender
    sender.circuit_breaker.reset()


def test_a_200_without_a_share_id_is_not_reported_as_a_send(live_sender, monkeypatch):
    """The fix. A 200 whose body changed shape carries no share id, and so is
    not a confirmed schedule. It must not be reported as success."""
    monkeypatch.setattr(
        client_module.requests, "post",
        lambda *a, **k: FakeResp(200, {"data": {"somethingElseEntirely": True}}),
    )

    result = live_sender.schedule_norm_share(content="A post.", scheduled_at_ms=_ms(), author_urn=URN)

    assert result["status"] != "success", (
        "a 200 with no share id was reported as a real send (invented success)"
    )
    assert result["status"] == "unknown"
    assert not result.get("scheduled_urn"), "a share id was claimed where LinkedIn sent none"
    assert "Check your scheduled posts on LinkedIn" in result["message"]


def test_a_200_with_an_in_band_error_body_is_not_a_send(live_sender, monkeypatch):
    """Voyager answers 200 with an error body instead of an HTTP error. No
    share id is present, so this is not a send either."""
    monkeypatch.setattr(
        client_module.requests, "post",
        lambda *a, **k: FakeResp(200, {"status": 422, "message": "BLOCKED_CONTENT", "code": "CONTENT_BLOCKED"}),
    )

    result = live_sender.schedule_norm_share(content="A post.", scheduled_at_ms=_ms(), author_urn=URN)

    assert result["status"] != "success", "a 200 error body was reported as a real send"
    assert result["status"] == "unknown"


def test_a_200_that_confirms_a_share_id_is_still_a_send(live_sender, monkeypatch):
    """Guards against over-correction: a genuine 200/201 that carries the share
    urn is still a confirmed send, in both the known shapes."""
    for body in ({"value": {"urn": "urn:li:share:7300000000000000001"}},
                 {"urn": "urn:li:share:7300000000000000002"}):
        monkeypatch.setattr(client_module.requests, "post", lambda *a, _b=body, **k: FakeResp(201, _b))
        result = live_sender.schedule_norm_share(content="A post.", scheduled_at_ms=_ms(), author_urn=URN)
        assert result["status"] == "success", result
        assert result["mode"] == "live"
        assert result["scheduled_urn"].startswith("urn:li:share:")


def test_the_unconfirmed_answer_keeps_the_body_for_diagnosis(live_sender, monkeypatch):
    """The owner's rehearsal is how the real success shape is learnt, so an
    unconfirmed 200 keeps LinkedIn's whole answer and its status on the result,
    which is what the send record stores."""
    body = {"data": {"unexpectedShape": "from a changed endpoint"}}
    monkeypatch.setattr(client_module.requests, "post", lambda *a, **k: FakeResp(200, body))

    result = live_sender.schedule_norm_share(content="A post.", scheduled_at_ms=_ms(), author_urn=URN)

    assert result.get("http_status") == 200
    assert result.get("response") == body or json.loads(result.get("answer") or "{}") == body
