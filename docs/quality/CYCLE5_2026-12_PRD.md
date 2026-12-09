# Cycle 5: launch hardening (December 2026)

## 1. Mandate

The owner's instruction of 2026-12-09, on reviving the project after five
weeks: restart Inox Hydra, be better at it, and move it toward being sold.

Cycle 5 hardens the product for its store launch. It adds no new section and
no new surface. The store submission itself is in flight separately (the
package and the listing text are ready); this cycle closes the gaps that would
embarrass a paid launch, and nothing else.

## 2. State at the start of the cycle

| Fact | Value |
| --- | --- |
| Live version | 2.15.0 (tag `f7ed2df`), schema 43 |
| Suite | 4,677 tests, green on the release commit |
| Defect backlog | None. Two TODO-shaped strings in the source, both user-facing copy |
| Live studio | Runs from the main checkout on 127.0.0.1:8000 against the real database |

Four disciplined cycles have left no defect backlog to mine. What stands
between the product and a confident paid launch is three things, and this
cycle is scoped to exactly those three.

1. The icon the product ships, on every user's toolbar and in the store
   listing, is a plain cyan placeholder square.
2. One real-world path, Send to LinkedIn, has never been exercised on a live
   account. It is off by default and behind a per-profile acknowledgement, but
   it has never been run end to end.
3. A short list of honest-numbers and consistency items was deferred at the
   end of cycle 4 (track 3), recorded in `docs/quality/cycle4/t3-honesty.md`.

## 3. Goals for 2.16.0

- The product's own icon is the mark the store listing carries, at every
  declared size, rendered from one source so the three can never disagree.
- Every deferred honest-numbers and consistency item is closed, so no screen
  states a figure it cannot stand behind.
- The one untested real-world path is either verified on the owner's own
  account or fenced so that every failure it can hit shows a clear, honest
  state in the studio and on the bot, never a silent drop and never an
  invented success.
- Zero new egress, zero new permission, no ranking of people by score, own
  data only, and no behaviour on LinkedIn a creator did not ask for. The
  posture statement and the terms reading are unchanged.

## 4. Non-goals

- No new section in the rail.
- No adoption of the OneView shell. That prototype is parked on branch
  `experiment/oneview-shell` for a later cycle to evaluate on its own.
- No re-key of network reading. It stays retired.
- No official posting route. Send to LinkedIn stays exactly as scoped in
  cycle 4 (decision D2): off by default, first profile only, acknowledged.

## 5. Rules of the cycle

The rules of cycles 1 to 4 hold unchanged, restated so no track looks them up.

- No em-dash and no en-dash in any tracked file. Stage before running
  `tests/test_phase4_algorithmic_safety.py`, which reads tracked files only.
- Nothing invented on screen. Every figure comes from a row. "Not measured"
  is a sentence, never a 0. A window label says which days a figure covers.
- One definition per figure. A threshold or a verdict lives in one place; a
  screen reads it, it does not restate it. A new rule gets a guard test, and
  the guard is falsified against the fault it is meant to catch before it is
  kept.
- Zero egress. Nothing new leaves the machine. If anything did, it would go
  through `egress.py` under a named category with the creator's consent, and
  the privacy policy would say so before it shipped.
- Token colours only, no hex literals, one `h1` per screen, help links only to
  help. The extension's own pages are held to this too.
- Process. This cycle has one implementer, so the three tracks are built in
  order (A, then B, then C) on the integration branch `qc5/integration` in the
  `inox-hydra-work` worktree, each track its own commits and its own record, one
  PR to `main` at the end. Never edit the main checkout; a live studio runs from
  it. Never a bare `git stash`. Run the suite from the worktree as CI runs it.
  Build the interface before any browser test. Commit small, in the repository's
  voice, ending each message with the attribution line in use.
- Migrations. One per track if needed, named for what it changes, renumbered
  at integration in merge order. Tests assert the name and the columns, never
  the number. Schema is expected to stay 43; Track C is the only candidate for
  migration 44, and only if it stores a rehearsal flag.
- Privacy. Before every push the diff is compared against the live database
  for real names and post text. The repository is public.
- Records. Each track writes `docs/quality/cycle5/<track>.md`: the item, what
  changed, the test that fails without it, how the guard was falsified, the
  review outcome. The coordinator assembles `CYCLE5_REGISTER.md` at the end.

## 6. Tracks

### Track A: the mark

The placeholder icon becomes the product's real mark: a white "IH" monogram on
a 135-degree sky-to-indigo gradient (`#0ea5e9` to `#6366f1`) with rounded
corners, which is the mark the popup already shows and the store listing will
carry.

- Render the icon at 16, 48 and 128 from one source, so the toolbar, the popup
  and the store agree. At 16 the two letters are unreadable, so that size uses
  a single "H".
- A tool in `tools/` renders them from the mark's definition, so a later brand
  change is one edit, not three hand-exported files.
- Repackage the extension (`tools/package_extension.py`) and refresh the store
  package under `~/.cache/inox-qc4/store/` (the zip, its SHA-256, and the size
  and hash lines in `SUBMISSION.md`).
- Keep `tests/test_store_listing_manifest.py` green: the three icons are
  declared, present, and exactly those pixel sizes. Add a test that the
  shipped icons are the mark and not the placeholder (a check on the rendered
  pixels, not the bytes), so the placeholder cannot return unnoticed.

This is the track that most directly supports the launch already in flight.

### Track B: the deferred honest-numbers items

Close the items deferred in `docs/quality/cycle4/t3-honesty.md`, each with a
failing test first.

- The colour cut: assessed and deferred. The cut is already a single source
  (`lib/results.ts`, enforced equal to the engine by
  `test_ratio_cut_is_one_number.py`), and "send the verdict from the engine"
  turned out to mean reshaping the `against_usual` payload across six backend and
  frontend readers for no change in any colour a creator sees. It is deferred to
  its own task; the track record explains why.
- S1: the score-ordering guard reads one line at a time and skips
  `studio/ui/src`; bring that directory under the guard.
- S2: the Queue reads its rhythm once a visit, so "Next 14 days" lags "Queued"
  after a queue action; read it after the action.
- S3: "Next 14 days" reads "Not measured" when no posts are imported even with
  posts queued; say what is true for queued posts.
- S4: Patterns' list-level fallback says "not enough posts" for a line that has
  enough posts and no ratio; separate the two cases.
- S6: Patterns' blurb and the first-run help still say "and how steadily you
  post"; match the copy to what the screen measures.
- S7: the lead stage post column is track 4's row 28; reconcile it.

(The labels S1 to S7 are the record's own in `cycle4/t3-honesty.md`; S5 was
closed in cycle 4, so it is not listed here.)

### Track C: Send to LinkedIn, verified or fenced

The one real-world path never run on a live account. Two parts.

- A rehearsal the owner runs once on a real account, from the steps already
  written at `~/.cache/inox-qc2/fixes/R6.json`, with its result recorded in
  the track's record. This is an owner action; the track supplies the harness
  and the checklist, not the live run.
- Harden the path so every failure the rehearsal can hit (no session, a stale
  session, a refused write, a changed scheduler shape) returns a clear, honest
  state in the studio and on the bot, never a silent drop and never an invented
  success. It stays off by default, first profile only, behind its per-profile
  acknowledgement. No automated posting is added.

This track bridges the launch (it de-risks the one path a paying creator could
be surprised by) and the product.

## 7. Release

PR to main, the 7 CI checks green on three operating systems plus the
clean-install job, annotated tag `v2.16.0`, the release run's three assets. If
the policy changed (it should not), rebuild and push the privacy page. Pull,
build the interface, and restart the live server from the main checkout, taking
the new PID from `ss`. Refresh the store package last, so its recorded size and
hash match the shipped build.

## 8. Risks

- Track C touches the one path that writes to LinkedIn's private scheduler. It
  is exercised only on the owner's own account, only with the explicit
  acknowledgement, and it stays off by default. Nothing in this cycle posts,
  comments, reacts, connects or messages on a creator's behalf.
- The icon change must not alter any permission or the set of declared icon
  sizes in the manifest, or it re-triggers store review and, for some
  permissions, disables the extension for existing users until they accept. The
  manifest test holds the declared set.
