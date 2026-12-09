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
  `INOX_HYDRA_HOME` sandbox, and removes them at the end.
- Test: `tests/test_qc5_b_autostart_isolation.py`. The first guard fails if the
  session's autostart directory is the real one; the second fails if enabling
  autostart during a test changes the real file.
- Falsified: with the redirection removed, a bare run (`XDG_CONFIG_HOME` unset)
  writes the real `~/.config/autostart`; with it in place the real file's
  modification time is unchanged across the run.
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
