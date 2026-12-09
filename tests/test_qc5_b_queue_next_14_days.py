"""
The next 14 days projection is a live queue fact, not the rhythm
================================================================
"Next 14 days: N queued, M slots" on the Queue read from the rhythm payload,
which the screen fetches once a visit. So the count lagged the "Queued" stat
after a post was queued (S2), and when no posts were imported the rhythm
payload returned early without it, so the line read "Not measured" beside a
real queue (S3). The projection is a live fact about the queue, so it moves to
the cadence health payload, which the screen refreshes every 30 seconds and
after a queue action, and the rhythm payload is left to the creator's measured
history (cycle 5, Track B).

These tests only ever add and remove their own rows: the suite seeds demo posts
once for the session, and a global delete here would pull them out from under
every later test.
"""

import os
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO_ROOT, "studio", "backend"))

import insights  # noqa: E402
from database import get_db, init_db, seed_initial_data  # noqa: E402
from scheduler import native_scheduler  # noqa: E402

SURFACE = os.path.join(REPO_ROOT, "studio", "ui", "src", "components", "QueueSurface.tsx")


@pytest.fixture(autouse=True)
def seeded_db():
    """A seeded, initialized sandbox DB, the same safe setup the scheduler suite
    uses. These tests add and remove only their own rows, never a global delete,
    so the session's demo posts survive for later tests."""
    init_db()
    seed_initial_data()
    yield


def _schedule(days_ahead):
    """Adds one scheduled post at days_ahead from now; returns its id to clean up."""
    when = (datetime.now(timezone.utc) + timedelta(days=days_ahead)).isoformat()
    post_id = f"n14_{uuid.uuid4().hex[:8]}"
    conn = get_db()
    with conn:
        conn.execute(
            "INSERT INTO posts (id, content, status, scheduled_for) VALUES (?, 'x', 'scheduled', ?)",
            (post_id, when),
        )
    conn.close()
    return post_id


def _delete(ids):
    conn = get_db()
    with conn:
        conn.executemany("DELETE FROM posts WHERE id = ?", [(i,) for i in ids])
    conn.close()


def _active_slots():
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM queue_slots WHERE is_active = 1").fetchone()[0]
    conn.close()
    return count


def test_the_health_payload_carries_the_next_14_days_projection():
    """The live health payload counts the posts queued into the next two weeks,
    and the active slots, so the screen no longer reads them off the rhythm."""
    base = native_scheduler.get_cadence_overview()
    assert "scheduled_next_14_days" in base and "weekly_slots" in base, (
        "the health payload does not carry the window count, so the screen still "
        "reads it from the rhythm payload it fetches once a visit"
    )
    ids = [_schedule(2), _schedule(5), _schedule(20)]  # two inside the window, one outside
    try:
        overview = native_scheduler.get_cadence_overview()
        assert overview["scheduled_next_14_days"] == base["scheduled_next_14_days"] + 2, (
            "the window count did not move by the two posts queued inside it"
        )
        assert overview["weekly_slots"] == _active_slots()
    finally:
        _delete(ids)


def test_the_rhythm_payload_no_longer_carries_the_queue_block():
    """With a post imported, the rhythm payload is built in full, and it no longer
    carries the queue projection: that moved to the live health payload, so it
    cannot go stale a visit at a time or vanish when nothing is imported."""
    urn = f"urn_qc5b_{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    try:
        with conn:
            conn.execute(
                "INSERT INTO own_posts (activity_urn, published_at, first_seen_at, last_seen_at) "
                "VALUES (?, ?, ?, ?)",
                (urn, now, now, now),
            )
        rhythm = insights.cadence_overview()
        assert rhythm.get("posts", 0) >= 1, "the rhythm payload did not read the imported post"
        assert "queue" not in rhythm, (
            "the queue projection still lives on the rhythm payload, where it goes "
            "stale after a queue action and is dropped when nothing is imported"
        )
    finally:
        with conn:
            conn.execute("DELETE FROM own_posts WHERE activity_urn = ?", (urn,))
        conn.close()


def test_the_queue_screen_reads_next_14_days_from_the_refreshed_health():
    """The Queue reads the count from the health payload it refreshes, outside the
    block gated on the rhythm, so it keeps step with the queue and shows before
    any post is imported."""
    with open(SURFACE, encoding="utf-8") as handle:
        source = handle.read()
    assert 'label="Next 14 days"' in source, "the Next 14 days line moved; update this guard"
    window = source[source.index('label="Next 14 days"'): source.index('label="Next 14 days"') + 220]
    assert "health.scheduled_next_14_days" in window, (
        "Next 14 days still reads a payload the screen fetches once a visit, so it "
        "lags the Queued stat after a post is queued"
    )
    assert "rhythm.queue" not in source, "the stale rhythm.queue source is still read on the Queue"
