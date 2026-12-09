"""
A test cannot write the user's real autostart file.
====================================================
Enabling autostart writes a desktop file under XDG_CONFIG_HOME, or under
~/.config when that is unset. INOX_HYDRA_HOME does not cover it, so a desktop
test that enabled autostart once wrote the user's real ~/.config/autostart,
pointing a reboot at a stale checkout and, through it, at an empty database.

conftest.py now redirects XDG_CONFIG_HOME for the whole session. These guards
hold the redirection in place: without it, the first test fails because the
startup directory is the real one, and the second fails because enabling
autostart changes the real file.

Strict Invariants:
- Zero em-dashes.
"""

import os

from studio.backend import desktop


def test_the_autostart_directory_is_sandboxed_away_from_the_real_config():
    """The session's autostart directory is not the user's real ~/.config one."""
    startup = desktop.get_startup_dir()
    real = os.path.join(os.path.expanduser("~"), ".config", "autostart")
    assert startup != real, (
        "the suite's autostart directory is the real one; a test could write it"
    )


def test_enabling_autostart_does_not_touch_the_real_user_config():
    """enable_autostart during a test must not create or change the real file."""
    real_file = os.path.join(
        os.path.expanduser("~"), ".config", "autostart", "inox-hydra.desktop"
    )
    existed = os.path.exists(real_file)
    before = os.path.getmtime(real_file) if existed else None

    desktop.enable_autostart()  # writes to the sandboxed XDG_CONFIG_HOME, if anywhere

    now_exists = os.path.exists(real_file)
    after = os.path.getmtime(real_file) if now_exists else None
    assert (existed, before) == (now_exists, after), (
        "enabling autostart from a test wrote the real ~/.config/autostart"
    )
