# Cycle 5, Track C: Send to LinkedIn, verified or fenced

The one real-world path never run on a live account. Two parts: harden every
failure the rehearsal can hit so it returns a clear, honest state and never a
silent drop or an invented success, and supply the harness and checklist for
the owner's one live run. Nothing here posts, comments, reacts, connects or
messages on a creator's behalf; the feature stays off by default, first profile
only, behind its one-time per-installation risk acknowledgement.

## What was already honest (verified, not changed)

Three of the four failures a rehearsal can hit were already returned as honest
states, and the tests that hold them were re-read rather than rewritten:

- No saved session. Refused before the client runs (`send_readiness` returns
  `no_session`), and a mock-shaped session that reaches the client returns
  `mode: mock`, which the route turns into a 409 that says nothing was sent.
  `tests/test_stage_to_linkedin.py::test_a_mock_result_is_never_reported_as_a_send`.
- A stale session. LinkedIn answers 401 or 403, which is returned as a refusal
  whose sentence names the re-sync, and the circuit breaker trips after three.
  `tests/test_qc_f1b_linkedin_send.py::test_a_refused_send_says_why_in_a_sentence`.
- A refused write. Any non-2xx is returned with LinkedIn's own reason when it
  gives one in JSON, and the row is not moved.
  `tests/test_stage_to_linkedin.py::test_the_record_is_written_only_after_linkedin_accepts`.

## C1: a changed scheduler shape is never an invented success (hardening)

The fourth failure, and the only code change in this track.

- Root cause. The scheduler is LinkedIn's private, undocumented Voyager
  endpoint. `schedule_norm_share` treated any 200 or 201 as a send: it read the
  share id as `value.urn or data.urn or ""` and returned `status: success`,
  `mode: live` even when that id was empty. A changed success shape, or one of
  Voyager's in-band 200 error bodies, would then be reported as done. The route
  moves the row to scheduled and says "LinkedIn is holding this post" on any
  such success, so the creator would be told a post was scheduled that LinkedIn
  never confirmed. That is the silent, invented success this product keeps
  removing, reachable by a change on LinkedIn's side with no change here.
- Change. `studio/backend/linkedin_client.py`: a 200 or 201 is a confirmed
  schedule only when it carries a share urn (`urn:li:...`). Anything else now
  returns `status: unknown` with a sentence telling the creator to check their
  scheduled posts on LinkedIn before sending again. The route already maps
  `unknown` to a 504 that records the send as unanswered and leaves the row a
  draft, so no new route code was needed and no post is moved on an unconfirmed
  answer. The whole body and the HTTP status are kept on the result, which the
  send record stores, so the real success shape can be read after the live run
  and the extraction calibrated. The breaker is still cleared on any 2xx,
  because a 200 means the session authenticated.
- Test that fails without it.
  `tests/test_qc5_c_changed_scheduler_shape.py`:
  `test_a_200_without_a_share_id_is_not_reported_as_a_send` and
  `test_a_200_with_an_in_band_error_body_is_not_a_send` both failed on the old
  code with "a 200 ... was reported as a real send". Two guards hold the line
  the other way: `test_a_200_that_confirms_a_share_id_is_still_a_send` (the
  genuine success, in both known body shapes) and
  `test_the_unconfirmed_answer_keeps_the_body_for_diagnosis`.
- How the guard was falsified. Reverting the client to its HEAD version makes
  the first two tests report `success`, and the subset of live-path tests
  behaves identically with and without the change (the same four pre-existing
  risk-acknowledgement ordering dependencies, no more), which places the four
  new passes on the change alone.
- Review outcome: accepted.

## What the first live rehearsal found

The owner ran the live rehearsal on their real account. Two findings.

- Finding 1 (C1 holds). The send refused rather than invent a success: readiness
  returned `author_unknown` and nothing was posted, because the studio did not
  know the owner's member id. The honest-state work above did exactly its job on
  a real account. No post was made.
- Finding 2 (the capture broke). The reason the id was unknown is that LinkedIn
  stopped putting it on the profile page. The bridge read the member id from the
  owner's own profile (`own_pages.js`), and on the owner's live profile there are
  now no `code` blocks, no `publicIdentifier` and no `fsd_profile` id anywhere in
  the HTML or in the React props the extension may read. The only id left on the
  page is a numeric `urn:li:member:<id>`. So page reading can no longer supply the
  author id, and a stale instruction told the owner to "press Sync" for an id the
  page no longer holds.

## C2: the author id is resolved from the creator's own /me (rehearsal finding)

- Decision. Source the id from the creator's own `/voyager/api/me` instead of the
  page. Chosen over a one-time manual entry and over shelving the feature, with
  the owner, knowing their account was flagged for scripted access the day before,
  so the cost of one added request was weighed deliberately.
- Boundary. The lookup is an authenticated request, so it is not done by the
  extension (which still reaches nothing, keeping the passive-observer boundary
  intact and `tests/test_passive_observer_boundary.py` green) and it is not done
  on a timer or a poll. It is done by the backend, behind the same egress gate as
  the send (`egress_guard`), and only from the send route the moment the creator
  presses Send. `/me` is about the creator alone, so any profile id in it is
  unambiguously theirs, which a profile page cannot promise.
- Change. `studio/backend/linkedin_client.py`: `owner_urn_from_me` reads the id
  from a `/me` reply (preferring `fsd_profile`, rewriting the `miniProfile` forms
  that carry the same id, keeping `person`/`member` as a last resort);
  `resolve_owner_member_urn` fetches `/me` once behind the gate and stores the id;
  `ensure_member_urn` returns the stored id and resolves only when it is not yet
  known. `studio/backend/app.py`: the send route calls `ensure_member_urn()` before
  readiness, so the id is resolved as part of the deliberate send; the
  `author_unknown` sentence no longer tells the owner to press Sync for an id the
  page cannot give. Stored on success, so `/me` is read at most once per session.
- Tests. `tests/test_qc5_c_author_id_resolution.py` covers the extractor and the
  resolve/remember/ensure steps (including that nothing leaves the process with
  egress off). `tests/test_qc2_r6_linkedin_send.py` adds a `/me` responder to the
  loopback LinkedIn and
  `test_the_member_id_is_resolved_from_me_when_the_bridge_did_not_send_it`, which
  sends with no synced id and asserts the id resolved from `/me` is the one named
  as the author and is then stored.
- Still the owner's to verify live: that a real `/me` on the owner's account
  yields a usable id and that the resolved author is accepted by normShares. The
  rehearsal below resumes once the extension is reloaded and sending is on.

## The owner's rehearsal (an owner action)

The live run is the owner's, on the owner's own account, with the one-time risk
acknowledgement given and `INOX_ALLOW_LINKEDIN_EGRESS=1` set. This track supplies
the harness and the checklist, not the live call.

Harness. `tests/test_qc2_r6_linkedin_send.py::FakeLinkedIn` is a loopback
stand-in for the normShares endpoint whose `reply` is a settable
`(status, body)`. Every failure above can be rehearsed against it with no live
account by setting `reply` to, in turn: a 401 (stale session), a 422 with a
JSON message (a refused write), a 200 with a changed body and no share id (the
C1 case), and a 201 with `{"value": {"urn": "urn:li:share:..."}}` (the success,
to read the shape the real account returns).

Checklist for the one live run, to record in this file afterwards:

1. Confirm readiness is green in the Publish dialog: it names the account and
   says "Sends as <Name> (linkedin.com/in/<vanity>)".
2. Send one real post for a time 15 to 20 minutes ahead. Confirm the dialog
   names the account and the local time, and that the post appears under your
   scheduled posts on LinkedIn.
3. Read the send record (GET /api/v1/posts/{id}/linkedin-send). Record the exact
   body LinkedIn returned on success, so C1's share-id extraction can be
   confirmed against the real shape.
4. Let the post publish at its time, or cancel it on LinkedIn before then.
5. Note anything the studio said that did not match what LinkedIn did.
