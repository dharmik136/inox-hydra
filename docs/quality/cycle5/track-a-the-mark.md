# Cycle 5, Track A: the mark

The extension shipped a placeholder icon: a flat cyan tile (`#0ea5e9`), the same
square at 16, 48 and 128, 444 bytes at the largest. It was the toolbar icon, and
it would have been the store icon. This track replaces it with the mark the
popup already wears.

## What changed

| Item | Change | Test that fails without it | Guard falsified |
| --- | --- | --- | --- |
| The icon is the mark | `studio/extension/icons/icon-16.png`, `icon-48.png`, `icon-128.png` are now a white "IH" monogram on a 135 degree sky to indigo gradient (`#0ea5e9` to `#6366f1`) with rounded corners, the same mark as `popup.html`'s `.logo`. At 16 the two letters are unreadable, so that size carries a single "H". | `tests/test_qc5_a_icon_is_the_mark.py` | Run against the placeholder it failed on both the white monogram check (0 near-white pixels) and the gradient check (every sampled pixel was exactly `#0ea5e9`), proving it catches the placeholder. |
| One source for the icon | `tools/render_extension_icons.py` renders the three from the mark's definition, so a brand change is one edit, not three hand exported files. It can also write the store listing images (128, 300) with `--listing`. | (tool, exercised by the guard above on its output) | n/a |

The corner radius (`7/32`), the gradient stops and the 135 degree angle are read
from `popup.html`, so the icon and the popup cannot drift.

## What was checked

- `tests/test_qc5_a_icon_is_the_mark.py`: the monogram is present, the gradient
  runs sky to indigo on the diagonal, and all three sizes share the look.
- `tests/test_store_listing_manifest.py` stays green: the three icons are
  declared, present, and exactly 16, 48 and 128 pixels. The declared set and the
  permissions are unchanged, so the change does not re-trigger store review for a
  new permission.
- `tools/package_extension.py` packs the extension with the new icons without
  complaint.

## Note raised during the track

Running the suite from a worktree without an isolated config directory let a
desktop test (`enable_autostart`) write the real `~/.config/autostart`
desktop file, pointing a reboot at the worktree instead of the main checkout.
This is a test isolation gap, not a product fault, but it endangered the live
studio's data once during this cycle. The suite should pin `XDG_CONFIG_HOME` to
a temporary directory for the whole run. Proposed as a cycle 5 addition (a
`conftest.py` autouse fixture), pending the owner's go.

## Review outcome

Accepted. The icon is the product's own mark at every declared size; the guard
catches a return of the placeholder; no permission or declared size changed.
