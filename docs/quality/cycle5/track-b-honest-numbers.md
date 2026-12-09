# Cycle 5, Track B: the honest-numbers and consistency items

The items cycle 4 deferred in `cycle4/t3-honesty.md`, each closed with a failing
test first, plus one hardening fix the cycle uncovered.

## B0: the suite cannot write the user's real autostart (hardening)

Found during Track A: running the suite without an isolated config directory let
`test_macos_linux_support.py` (through `enable_autostart`) write the real
`~/.config/autostart/inox-hydra.desktop`, pointing a reboot at a stale checkout
and, through it, at an empty database. `INOX_HYDRA_HOME` sandboxes the studio
home but not `XDG_CONFIG_HOME`, where the autostart file lives.

- Change: `tests/conftest.py` now redirects `XDG_CONFIG_HOME` and `XDG_DATA_HOME`
  to throwaway directories for the session, alongside the existing
  `INOX_HYDRA_HOME` sandbox, and removes them at the end. The redirect is
  unconditional, not only when the variables are unset: a CI runner (and some
  desktops) set `XDG_CONFIG_HOME` to the real `~/.config`, and honouring that
  left the real autostart file exposed. The first push failed this way in CI
  before the redirect was made unconditional.
- Test: `tests/test_qc5_b_autostart_isolation.py`. The first guard fails if the
  session's autostart directory is the real one; the second fails if enabling
  autostart during a test changes the real file. Both were falsified by running
  with `XDG_CONFIG_HOME` set to a real-style path, which is the CI condition.
- Review outcome: accepted.

## S1: the no-ranking-by-score guard now covers the interface

The backend guard walked `studio/backend` only, so a screen could re-sort people
by the `icp_score` it is handed, which the backend is careful never to do.

- Change: `tests/test_no_ranking_of_people_by_score.py` now also walks
  `studio/ui/src` for a `.sort`, `sortBy` or `orderBy` on `icp_score` or
  `sort_score`. The detector reads a window after each sort, not one line, so a
  comparator split across lines is caught too.
- Test: `test_the_ui_guard_catches_a_sort_by_score` (falsification, inline and
  multi-line and aliased, with a by-name sort and a hook-velocity sort as the
  negatives) and `test_no_ui_component_orders_people_by_their_score`.
- The interface has no such sort today, so the scan passes; the guard holds it
  that way.
- Review outcome: accepted.

## S6: the Patterns blurb and first-run help no longer claim the rhythm

Cycle 4 moved "how steadily you post" from Patterns to the Queue, and Patterns'
own title became "What your own posts suggest". The nav blurb
(`studio/ui/src/lib/navigation.ts`) and the first-run help table
(`studio/docs/help/open-the-studio-for-the-first-time.md`) still appended "and
how steadily you post", a claim the screen no longer makes.

- Change: both now read "What your own posts suggest, and how they settle". The
  settle curve ("How your posts settle") is a real Patterns section, so the
  second clause is true of the screen.
- Test: `test_the_patterns_blurb_and_help_do_not_claim_the_rhythm` in
  `tests/test_qc4_t3_cadence_moved_to_queue.py` reads the nav entry and the help
  row and fails if either claims the rhythm. It failed on the old copy.
- Review outcome: accepted.

## S4: the Patterns fallback separates "no ratio" from "too few posts"

Per-line, Patterns already named the two verdicts apart. But when the "Went with
more or fewer reactions" list was empty because every line was `not_measured`
(enough posts on both sides, but a median of 0 reactions on the side without the
form, so no ratio), the list-level fallback still read "NO FORM HAS ENOUGH POSTS
WITH REACTIONS RECORDED ON BOTH SIDES YET", which is the too-few case.

- Change: `studio/ui/src/components/PatternsSurface.tsx` adds an `unmeasured`
  branch before the too-few fallback. When the list is empty only because the
  lines were unmeasured, the list stays empty and the existing "NO RATIO CAN BE
  MEASURED FOR ..." note names the forms and why. The too-few wording shows only
  when there are genuinely too few posts.
- Test:
  `test_the_empty_list_fallback_does_not_claim_too_few_posts_when_lines_were_unmeasured`
  in `tests/test_qc4_t3_patterns_not_measured_wording.py`, which failed before
  the branch existed.
- Review outcome: accepted.

## S7: the lead stage post column was already closed in cycle 4

The cycle 4 track 3 record listed S7 ("the lead stage post column is track 4's,
row 28") as deferred, but it was a cross-reference, not an open defect: the
coordinator assigned row 28 to track 4, which built it. `lead_stage_events`
carries `post_urn` (migration 34, `studio/backend/migrations.py`), `leads.py`
writes it, and `tests/test_qc4_t4b_stage_post.py` (5 tests, four falsifications)
holds it. Verified green in this cycle; no change needed.
- Review outcome: closed, verified against the shipped code.

## The colour cut: assessed and deferred, with the single source kept

The deferred note read: "lib/results.ts still mirrors the engine's 1.25 and 0.8;
the engine should send each row's verdict." On assessment, this is larger and
riskier than it reads, and it is deferred rather than taken on in a
launch-hardening cycle.

- The number does not drift today: it lives once in
  `studio/ui/src/lib/results.ts`, and `tests/test_ratio_cut_is_one_number.py`
  fails if it is not equal to the engine's (`results.NOTABLE_HIGH`,
  `results.NOTABLE_LOW`), while `test_no_surface_carries_a_cut_of_its_own` fails
  if any screen carries a cut of its own. The single source is already enforced.
- "The engine sends each row's verdict" is not a four-component change. Only
  Patterns has a verdict in its payload (`line.difference.verdict`). The other
  three surfaces (Posts, Today, Post detail) colour an "against your usual"
  ratio, built by `results.against_usual`, whose shape is `Dict[str, float]` (a
  metric to a ratio) and is read by at least six places, backend and frontend
  (`record_cards.py`, `evidence_briefing.py`, `record_model.py`, `insights.py`,
  `today.py`, and the interface types). Carrying a verdict means changing that
  shape across all of them.
- The change would alter no colour a creator sees: the verdict the engine would
  send is the one `verdictOf` already computes from the same cut. It is an
  internal move, for zero user-facing gain, touching a core payload across the
  product, which is the wrong trade in a cycle whose point is a safe launch.

Deferred to its own task, which should change the `against_usual` payload shape
once, with its own tests, not alongside a launch. The guard tests above hold the
single source in the meantime.
- Review outcome: deferred, documented, single source intact.

## S2 and S3: the next 14 days projection is a live queue fact

Both defects were one mis-filing. "Next 14 days" on the Queue, and "Queued,
next 14 days" in Today's Next out panel, read their count from the rhythm
payload (`insights.cadence_overview`, `fetchCadenceInsights`), which the Queue
screen fetched once a visit. So the count lagged the "Queued" stat after a post
was queued (S2), and because that payload returns early with just `{"posts": 0}`
when no posts are imported, the count was dropped and the line read "Not
measured" beside a real queue (S3).

The projection is a live fact about the queue, not the creator's measured
rhythm, so it moves to the cadence health payload, read on every refresh and
after every queue action.

- Backend: `scheduler.get_cadence_overview` now returns `scheduled_next_14_days`
  and `weekly_slots`; `insights.cadence_overview` no longer computes or returns
  its `queue` block, so the figure has one definition and the early return can no
  longer drop it.
- Frontend: `CadenceHealth` gains the two fields and `CadenceInsights` loses
  `queue`. `QueueSurface` renders "Next 14 days" from `health`, outside the block
  gated on the rhythm, so it shows whether or not the rhythm has been read.
  `TodaySurface`'s Next out panel reads a live `fetchCadenceHealth` instead of
  the rhythm's dropped `queue`.
- Tests: `tests/test_qc5_b_queue_next_14_days.py` (3): the health payload carries
  the window count (as a delta over two posts queued into it) and the active
  slots; the rhythm payload no longer carries the block; and the Queue screen
  reads the figure from the refreshed health payload. All failed first. The test
  adds and removes only its own rows: an earlier version deleted all posts and
  own_posts, which pulled the session's demo seed out from under the tests that
  run after it (`test_studio_backend`, `test_rate_limiter`) and failed them in
  CI. That taught the rule, now followed here.
- Review outcome: accepted. CI also surfaced a pre-existing, unrelated
  time-bomb, `test_scheduler_cadence.py::test_canonical_utc_db_storage`, which
  hardcoded a `2026-11-15` scheduled date the queue refused once it fell into the
  past (a 400 on every checkout, main included). It was fixed in passing to a
  computed future date, so the release could go green; see the register.
