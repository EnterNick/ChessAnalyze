"""Fast lifecycle hooks. Called before Qt, SQLite, or the UCI engine is loaded."""

import sys
from pathlib import Path


def register_pgn(executable, remove=False):
    """Offer Open with in this user's profile, preserving the default PGN handler."""
    import winreg

    prefix = "Software\\Classes\\"
    prog_id = "ChessAnalyze.Game"
    command = prog_id + r"\shell\open\command"
    choices = r".pgn\OpenWithProgids"
    if remove:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, prefix + choices, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, prog_id)
        except FileNotFoundError:
            pass
        for item in (command, prog_id + r"\shell\open", prog_id + r"\shell", prog_id):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, prefix + item)
            except FileNotFoundError:
                pass
        return
    for item, name, value in ((prog_id, "", "ChessAnalyze"), (command, "", f'"{executable}" "%1"'),
                              (choices, prog_id, "")):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, prefix + item) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def startup():
    binary = Path(sys.executable).resolve().parent
    if not getattr(sys, "frozen", False):
        binary = Path(__file__).resolve().parents[1]
    if not (binary / "sq.version").is_file():
        return
    import velopack

    app = velopack.App().set_args(sys.argv[1:]).set_auto_apply_on_startup(False)
    if sys.platform == "win32" and (binary.parent / "Update.exe").is_file():
        executable = binary / "ChessAnalyze.exe"

        def association(*_):
            try:
                register_pgn(executable, "--veloapp-uninstall" in sys.argv[1:])
            except OSError:
                # Missing optional shell integration must not block launch.
                pass

        app = app.on_after_install_fast_callback(association)
        app = app.on_after_update_fast_callback(association)
        app = app.on_before_uninstall_fast_callback(association)
    app.run()
