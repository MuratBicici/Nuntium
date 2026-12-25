"""Puts the engine, the inbox and the panel together."""

from pathlib import Path
from typing import ClassVar

from iumkit.manifest import Manifest
from iumkit.module import Module, run
from iumkit.paths import module_root
from PySide6.QtCore import QRect, Slot
from PySide6.QtGui import QCursor, QGuiApplication

from .cards import Cards
from .inbox import Inbox

HERE = Path(__file__).resolve().parent
WIDTH = 440


def place(screen: QRect, anchor: QRect | None = None) -> tuple[QRect, dict]:
    """Along the right edge of the free part of the screen, its whole height; along the left one when the bar piece that opened it is in that half."""
    width = min(WIDTH, screen.width())
    left = anchor is not None and anchor.center().x() < screen.center().x()
    return QRect(screen.left() if left else screen.right() + 1 - width, screen.top(), width, screen.height()), {"fromLeft": left}


class Nuntium(Module):
    defaults: ClassVar[dict] = {"shortcut": "ctrl+alt+n", "count": True, "cards": "center"}

    def __init__(self, qt, manifest=None, folder=HERE, host=None, source=None, pictures=None) -> None:
        super().__init__(qt, manifest or Manifest.load(HERE / "module.json"), folder, host=host)
        self.inbox = Inbox(self.i18n, module_root(self.manifest.id) / "pictures", source=source, pictures=pictures)
        self.cards = Cards({"theme": self.theme, "i18n": self.i18n}, side=lambda: self.settings.get("cards"))  # for the other modules in the same host (see cards.py)

    def context(self):
        return {"inbox": self.inbox, "nuntium": self}

    def area(self, command: str):
        point = self.anchor.center() if self.anchor is not None else QCursor.pos()
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        return place(screen.availableGeometry(), self.anchor)

    def opened(self) -> None:
        self.inbox.set_open(True)

    @Slot()
    def closed(self) -> None:
        self.inbox.set_open(False)
        super().closed()

    def stop(self) -> None:
        self.cards.stop()
        self.inbox.stop()
        super().stop()


def main() -> int:
    return run(Nuntium, HERE)
