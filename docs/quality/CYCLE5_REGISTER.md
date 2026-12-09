# Cycle 5 register (December 2026)

What cycle 5 shipped in 2.16.0 and where each track's record is. The PRD is
`docs/quality/CYCLE5_2026-12_PRD.md`.

## How the cycle ran

Cycle 5 was a launch-hardening cycle on the owner's direction of 2026-12-09,
run on one branch (`qc5/integration`) with a failing test before each change
and a per-item commit. Track A rendered the product's mark; Track B went through
the honest-numbers list the earlier cycles had deferred; Track C (Send to
LinkedIn, verified or fenced) was held for its own cycle because its core test
has to run on the owner's real LinkedIn account. No migration: the schema stays
at 43.

## In 2.16.0

Tracks A and B, on the owner's "cut 2.16.0 now with A and B" of 2026-12-09.

| Track | Record | What it gave the creator |
| --- | --- | --- |
| A, the mark | `docs/quality/cycle5/track-a-the-mark.md` | The extension's toolbar and store icon is the IH monogram the studio shows, in place of the placeholder square, rendered from one tool at every size |
| B, honest numbers | `docs/quality/cycle5/track-b-honest-numbers.md` | "Next 14 days" keeps step with the queue and shows before any posts are imported; Patterns tells "no ratio" apart from "too few posts"; the Patterns blurb and first-run help describe what the screen measures |

### What Track B held

The suite could rewrite the owner's real autostart file during a test (the
data-loss bug): the test sandbox now redirects `XDG_CONFIG_HOME` and
`XDG_DATA_HOME`, with a guard that fails if the real file is touched. The "Next
14 days" count moved off the once-a-visit rhythm payload onto the live cadence
health payload, so it has one definition and keeps step with the queue. Two list
items were closed without a code change: the lead stage post column (reassigned
to track 4 in cycle 4 and built there, verified green), and the colour cut
(already a single source enforced by a test; sending the verdict from the engine
would reshape a core payload across six readers for no change in any colour, so
it was deferred to its own task and documented).

### What the release CI surfaced

Cutting 2.16.0 ran the full suite in CI, which caught three things the local,
targeted runs had not. The autostart redirect was conditional and a CI runner
sets `XDG_CONFIG_HOME` to the real `~/.config`, so the data-loss guard was
skipped there; it is now unconditional. The Track B queue test deleted all posts
and did not restore the session's demo seed, failing the tests that run after it;
it now touches only its own rows. And a pre-existing time-bomb,
`test_scheduler_cadence.py::test_canonical_utc_db_storage`, had hardcoded a
`2026-11-15` date the queue refused once it was in the past, so it returned 400
and failed on every checkout, main included; it was fixed in passing to a
computed future date.

## Carried to a later cycle

| Work | Why it waits |
| --- | --- |
| Track C, Send to LinkedIn verified or fenced | The hardening can be done alone, but the core test has to run on the owner's real LinkedIn account |
| The colour cut | A single source already holds the cut; the engine-sends-the-verdict refactor is its own task, not launch work. See `docs/quality/cycle5/track-b-honest-numbers.md` |

## Owner actions

Register the Chrome Web Store and Edge Partner Center developer accounts, then
walk the store submissions field by field. Run the Send to LinkedIn live test on
a real account when Track C is picked up. From earlier cycles, unchanged: the
lawyer's reading of the privacy policy, the Community Management API application
and LinkedIn enabling PKCE for posting, and signing the store packages.
