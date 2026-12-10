"""
Send to LinkedIn: the author id is resolved from the creator's own /me.
========================================================================

Cycle 5, Track C, rehearsal finding 2. The bridge used to read the creator's
member id (the author LinkedIn needs for a scheduled post) from their own
profile page. LinkedIn stopped putting it there: on the owner's live profile
there are no code blocks, nothing in the HTML, and nothing in the React props
the extension may read. The only id left on the page is a numeric member id.

So the id is read instead from the creator's own /voyager/api/me, which is
about the creator alone and still carries it. That is an authenticated request,
so it stays behind the same egress gate as the send and happens only as part of
a send the creator asked for, never a background poll: the passive-observer
boundary holds (the extension reaches nothing new), and the one added call is
the one Send already implies. It is stored, so it is read at most once.

These tests cover the pure extraction (owner_urn_from_me) and the client's
resolve / remember / ensure steps. The route wiring (resolve before readiness,
the id named as the author, no second /me) is covered end to end against the
loopback LinkedIn in test_qc2_r6_linkedin_send.py.
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "studio", "backend")))

import linkedin_client as client_module  # noqa: E402

owner = client_module.owner_urn_from_me


class FakeResp:
    """What requests.get returns: a status, a body, and .json()/.text."""

    def __init__(self, status_code, body):
        self.status_code = status_code
        self.text = json.dumps(body) if isinstance(body, (dict, list)) else str(body)

    def json(self):
        return json.loads(self.text)


# ---------------------------------------------------------------------------
# The pure extractor
# ---------------------------------------------------------------------------

def test_a_direct_fsd_profile_id_is_used_as_is():
    me = {"included": [{"entityUrn": "urn:li:fsd_profile:ACoAADIRECT01"}]}
    assert owner(me) == "urn:li:fsd_profile:ACoAADIRECT01"


def test_a_miniprofile_id_is_rewritten_to_fsd_profile():
    # /me carries the id under a miniProfile entity, which is the same <id> as
    # the fsd_profile the scheduler wants, so every miniProfile form maps to it.
    for kind in ("fs_miniProfile", "fsd_miniProfile", "miniProfile"):
        me = {"data": {"*miniProfile": f"urn:li:{kind}:ACoAAMINI0002"}}
        assert owner(me) == "urn:li:fsd_profile:ACoAAMINI0002", kind


def test_the_fsd_profile_form_is_preferred_over_person_or_member():
    me = {
        "a": "urn:li:member:4242424242",
        "b": "urn:li:person:ACoAAPERSON01",
        "c": "urn:li:fsd_profile:ACoAAWANTED01",
    }
    assert owner(me) == "urn:li:fsd_profile:ACoAAWANTED01"


def test_a_person_or_member_id_is_the_last_resort():
    assert owner({"x": "urn:li:member:4242424242"}) == "urn:li:member:4242424242"
    assert owner({"x": "urn:li:person:ACoAAP1"}) == "urn:li:person:ACoAAP1"


def test_a_reply_with_no_usable_id_is_none():
    assert owner({"data": {"somethingElse": True}}) is None
    assert owner({}) is None


def test_something_that_is_not_json_serialisable_is_none_not_a_crash():
    assert owner(object()) is None


# ---------------------------------------------------------------------------
# resolve / remember / ensure at the client
# ---------------------------------------------------------------------------

LIVE_LI_AT = "AQEDAlive_shaped"


@pytest.fixture
def resolver(monkeypatch):
    """A saved first-profile session with a vanity but no member id, egress on."""
    monkeypatch.setenv("INOX_ALLOW_LINKEDIN_EGRESS", "1")
    monkeypatch.delenv("INOX_NO_EGRESS", raising=False)
    lc = client_module.linkedin_client
    lc.save_tokens(LIVE_LI_AT, '"ajax:1"', {"vanity": "qc5c-creator", "member_urn": None})
    lc.circuit_breaker.reset()
    monkeypatch.setattr(lc.circuit_breaker, "can_execute", lambda: True)
    yield lc
    lc.clear_tokens()
    lc.circuit_breaker.reset()


def test_resolve_reads_the_id_from_me_and_stores_it(resolver, monkeypatch):
    me = {"included": [{"entityUrn": "urn:li:fs_miniProfile:ACoAARESOLVE01", "publicIdentifier": "qc5c-creator"}]}
    monkeypatch.setattr(client_module.requests, "get", lambda *a, **k: FakeResp(200, me))

    urn = resolver.resolve_owner_member_urn()

    assert urn == "urn:li:fsd_profile:ACoAARESOLVE01"
    assert resolver.session_account()["member_urn"] == "urn:li:fsd_profile:ACoAARESOLVE01"


def test_resolve_makes_no_call_when_egress_is_off(monkeypatch):
    monkeypatch.delenv("INOX_ALLOW_LINKEDIN_EGRESS", raising=False)
    lc = client_module.linkedin_client
    lc.save_tokens(LIVE_LI_AT, '"ajax:1"', {"vanity": "qc5c-creator", "member_urn": None})
    lc.circuit_breaker.reset()
    monkeypatch.setattr(lc.circuit_breaker, "can_execute", lambda: True)
    calls = []
    monkeypatch.setattr(client_module.requests, "get", lambda *a, **k: calls.append(1) or FakeResp(200, {}))
    try:
        assert lc.resolve_owner_member_urn() is None
        assert calls == [], "a /me request escaped the egress gate"
        assert lc.session_account()["member_urn"] is None
    finally:
        lc.clear_tokens()


def test_resolve_leaves_the_id_unknown_when_me_carries_none(resolver, monkeypatch):
    monkeypatch.setattr(client_module.requests, "get", lambda *a, **k: FakeResp(200, {"data": {}}))
    assert resolver.resolve_owner_member_urn() is None
    assert resolver.session_account()["member_urn"] is None


def test_ensure_returns_the_stored_id_without_calling(monkeypatch):
    lc = client_module.linkedin_client
    lc.save_tokens(LIVE_LI_AT, '"ajax:1"', {"vanity": "qc5c-creator", "member_urn": "urn:li:fsd_profile:ACoAASTORED1"})
    monkeypatch.setenv("INOX_ALLOW_LINKEDIN_EGRESS", "1")

    def boom(*a, **k):
        raise AssertionError("ensure_member_urn called /me though the id was already stored")

    monkeypatch.setattr(client_module.requests, "get", boom)
    try:
        assert lc.ensure_member_urn() == "urn:li:fsd_profile:ACoAASTORED1"
    finally:
        lc.clear_tokens()


def test_remember_needs_an_account_and_a_real_urn(monkeypatch):
    lc = client_module.linkedin_client
    # Nothing saved: a member id with no account to name is not stored.
    lc.clear_tokens()
    assert lc.remember_member_urn("urn:li:fsd_profile:ACoAANOACCOUNT") is False

    lc.save_tokens(LIVE_LI_AT, '"ajax:1"', {"vanity": "qc5c-creator", "member_urn": None})
    try:
        assert lc.remember_member_urn("not-a-urn") is False
        assert lc.session_account()["member_urn"] is None
        assert lc.remember_member_urn("urn:li:fsd_profile:ACoAAGOOD01") is True
        assert lc.session_account()["member_urn"] == "urn:li:fsd_profile:ACoAAGOOD01"
    finally:
        lc.clear_tokens()
