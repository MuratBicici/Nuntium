"""Cards for the other modules: small, on top, at the top of the screen, one under another. They never take the focus.

A module that runs in the same host asks for them (see iumkit's `Module.neighbour`):

    cards = self.neighbour("nuntium").cards
    cards.show("kalendium/timer", {"text": "5 minutes are up", "glyph": "時", "busy": True,
                                   "actions": [{"id": "snooze", "label": "+5 min"}, {"id": "ok", "label": "OK", "strong": True}]})
    cards.acted.connect(lambda key, action: ...)   # a button was pressed; the card goes by itself
    cards.update("kalendium/timer", {"busy": False})
    cards.withdraw("kalendium/timer")

The window is made by QML (see iumkit.window), with an engine of its own, and is gone from memory when the last card has left.
"""

import logging
from pathlib import Path

from iumkit.window import HERE as ENGINE_HERE
from PySide6.QtCore import QAbstractListModel, QByteArray, QCoreApplication, QEvent, QModelIndex, QObject, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine

log = logging.getLogger("nuntium")
HERE = Path(__file__).resolve().parent
WIDTH, CARD, GAP, MOST = 460, 86, 8, 4  # a card's height with the gap under it; at most four at once, the oldest go first


def cards_area(screen: QRect, count: int, side: str = "center") -> QRect:
    height = max(1, count) * (CARD + GAP) + 4
    left = {"left": 6, "right": screen.width() - WIDTH - 6}.get(side, (screen.width() - WIDTH) // 2)
    return QRect(screen.left() + left, screen.top() + 6, WIDTH, height)


def clean(card: dict) -> dict:
    """What QML reads, with the types it expects. Unknown keys are dropped."""
    actions = [{"id": str(a.get("id", "")), "label": str(a.get("label", "")), "strong": bool(a.get("strong", False))}
               for a in card.get("actions", []) if isinstance(a, dict) and a.get("id")][:3]
    return {"text": str(card.get("text", "")), "glyph": str(card.get("glyph", ""))[:2], "icon": str(card.get("icon", "")),
            "busy": bool(card.get("busy", False)), "actions": actions}


class CardList(QAbstractListModel):
    ROLES = ("key", "text", "glyph", "icon", "busy", "actions", "leaving")

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[dict] = []

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + i: QByteArray(role.encode()) for i, role in enumerate(self.ROLES)}

    def rowCount(self, parent=QModelIndex()):  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        number = role - Qt.ItemDataRole.UserRole
        return self.rows[index.row()][self.ROLES[number]] if 0 <= number < len(self.ROLES) else None

    def at(self, key: str) -> int:
        return next((i for i, r in enumerate(self.rows) if r["key"] == key), -1)

    def put(self, row: dict) -> None:
        i = self.at(row["key"])
        if i < 0:
            self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
            self.rows.append(row)
            self.endInsertRows()
        else:
            self.rows[i] = row
            self.dataChanged.emit(self.index(i), self.index(i))

    def take(self, key: str) -> None:
        i = self.at(key)
        if i >= 0:
            self.beginRemoveRows(QModelIndex(), i, i)
            del self.rows[i]
            self.endRemoveRows()


class Cards(QObject):
    acted = Signal(str, str)  # card key, action id

    def __init__(self, context: dict[str, object], side=lambda: "center") -> None:
        super().__init__()
        self._context, self._side = context, side
        self.model = CardList()
        self._engine: QQmlEngine | None = None
        self._component: QQmlComponent | None = None
        self.window = None
        self.model.rowsInserted.connect(self._fit)
        self.model.rowsRemoved.connect(self._fit)

    # --- for the other modules ---
    def show(self, key: str, card: dict) -> None:
        """Shows a card, or changes the one with that key in place."""
        i = self.model.at(key)
        self.model.put({"key": key, **clean(card), "leaving": False})
        if i < 0:
            waiting = [r["key"] for r in self.model.rows if not r["leaving"]]
            for old in waiting[:-MOST]:
                self.withdraw(old)
        self._open()

    def update(self, key: str, changes: dict) -> None:
        i = self.model.at(key)
        if i >= 0:
            row = self.model.rows[i]
            self.model.put({**row, **clean({**row, **changes}), "key": key, "leaving": row["leaving"]})

    def withdraw(self, key: str) -> None:
        """Slides the card away; it is gone when its animation ends."""
        i = self.model.at(key)
        if i >= 0 and not self.model.rows[i]["leaving"]:
            self.model.put({**self.model.rows[i], "leaving": True})

    def keys(self) -> list[str]:
        return [r["key"] for r in self.model.rows if not r["leaving"]]

    # --- from QML ---
    @Slot(str, str)
    def press(self, key: str, action: str) -> None:
        self.withdraw(key)
        self.acted.emit(key, action)

    @Slot(str)
    def gone(self, key: str) -> None:
        # called from the card's own animation: removed after it has finished
        QTimer.singleShot(0, self, lambda: self._gone(key))

    def _gone(self, key: str) -> None:
        i = self.model.at(key)
        if i >= 0 and self.model.rows[i]["leaving"]:
            self.model.take(key)
        if not self.model.rows:
            self.close_now()

    # --- the window ---
    def _screen(self) -> QRect:
        return QGuiApplication.primaryScreen().availableGeometry()

    def _open(self) -> None:
        if self.window is not None:
            self._fit()
            return
        self._engine = QQmlEngine(self)
        self._engine.addImportPath(str(ENGINE_HERE / "qml"))
        self._engine.warnings.connect(lambda found: [log.warning("QML: %s", w.toString()) for w in found])
        for name, value in {**self._context, "cards": self}.items():
            self._engine.rootContext().setContextProperty(name, value)
        self._component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(HERE / "qml" / "Cards.qml")), self._engine)
        self.window = self._component.create()
        if self.window is None:
            log.error("The cards could not be loaded: %s", self._component.errorString())
            self.close_now()
            return
        self.window.setProperty("model", self.model)
        self._fit()
        self.window.show()

    def _fit(self) -> None:
        if self.window is not None and self.model.rows:
            self.window.setGeometry(cards_area(self._screen(), len(self.model.rows), self._side()))

    def close_now(self) -> None:
        window, component, engine = self.window, self._component, self._engine
        self.window = self._component = self._engine = None
        if window is not None:
            window.hide()
        for part in (window, component, engine):  # in this order
            if part is not None:
                part.deleteLater()
                QCoreApplication.sendPostedEvents(part, QEvent.Type.DeferredDelete)

    def stop(self) -> None:
        self.model.beginResetModel()
        self.model.rows.clear()
        self.model.endResetModel()
        self.close_now()
