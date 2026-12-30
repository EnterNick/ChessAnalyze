"""Opt-in desktop integration for a movable Linux AppImage. No shell or root access."""

import os
from pathlib import Path

from PySide6.QtCore import QProcess, QStandardPaths

from .localfiles import atomic_file

IDENTIFIER = "chessanalyze-appimage"
MARKER = "X-ChessAnalyze-AppImage=true"
LOGO = Path(__file__).parent / "ui/images/logo.svg"


def command(image):
    name = str(image)
    if not image.is_absolute() or "=" in name or any(ord(char) < 32 for char in name):
        raise ValueError("Перенесите AppImage в папку с обычным именем без знака равенства.")
    # Desktop Entry quoting is decoded after unescaping the string value.
    quoted = "".join("\\" + char if char in '"`$\\' else char for char in name)
    argument = quoted.replace("\\", "\\\\").replace("%", "%%")
    return f'Exec="{argument}" %f'


class MenuEntry:
    def __init__(self, base, image):
        self.launcher = base / "applications" / (IDENTIFIER + ".desktop")
        self.icon = base / "icons/hicolor/scalable/apps" / (IDENTIFIER + ".svg")
        self.image = image

    @classmethod
    def current(cls):
        data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
        return cls(Path(data), Path(os.environ["APPIMAGE"]))

    def action(self):
        if self.launcher.is_symlink() or self.icon.is_symlink():
            raise ValueError("Вместо ярлыка или значка найдена ссылка. Проверьте папку меню.")
        if not self.launcher.exists():
            if self.icon.exists() and self.icon.read_bytes() != LOGO.read_bytes():
                raise ValueError("Этот значок уже используется. Проверьте папку меню.")
            return "add"
        lines = self.launcher.read_text(encoding="utf-8").splitlines()
        if MARKER not in lines:
            raise ValueError("Файл меню уже занят другим приложением.")
        if command(self.image) not in lines or not self.icon.is_file():
            return "move"
        return "remove"

    def change(self, choice):
        if choice != self.action():
            raise ValueError("Ярлык изменился. Откройте настройки заново.")
        if choice == "remove":
            self.launcher.unlink()
            if self.icon.read_bytes() == LOGO.read_bytes():
                self.icon.unlink()
        else:
            if not self.image.is_file() or not os.access(self.image, os.X_OK):
                raise ValueError("Проверьте расположение AppImage и право на запуск.")
            entry = f"""[Desktop Entry]
Type=Application
Name=ChessAnalyze
{command(self.image)}
Icon={IDENTIFIER}
Terminal=false
Categories=Game;BoardGame;
MimeType=application/vnd.chess-pgn;
{MARKER}
"""
            self.icon.parent.mkdir(parents=True, exist_ok=True)
            self.launcher.parent.mkdir(parents=True, exist_ok=True)
            with atomic_file(self.icon) as out:
                out.write(LOGO.read_bytes())
            with atomic_file(self.launcher) as out:
                out.write(entry.encode("utf-8"))
        updater = "/usr/bin/update-desktop-database"
        if Path(updater).is_file():
            QProcess.startDetached(updater, [str(self.launcher.parent)])
