"""The Qt side: the notifications as rows for the panel, the count for the bar, Do Not Disturb. Windows is asked on a worker thread."""

import asyncio
import logging
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QAbstractListModel, QByteArray, QModelIndex, QObject, Qt, QTimer, Signal, Slot

log = logging.getLogger("nuntium")
OPEN_EVERY, CLOSED_EVERY = 1.5, 4.0  # seconds between looks: the panel is open, or only the bar's count needs it
HIDDEN_FOR = 4.0  # a removed notification stays out of the list this long, even if Windows still lists it


class Rows(QAbstractListModel):
    """Group headers and cards. Rows are moved, changed and taken out one by one, so the list animates instead of being rebuilt."""

    ROLES = ("key", "kind", "app", "name", "icon", "title", "body", "time", "logo", "round", "image", "count", "expanded")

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

    def apply(self, rows: list[dict]) -> None:
        wanted = {r["key"] for r in rows}
        for i in reversed(range(len(self.rows))):
            if self.rows[i]["key"] not in wanted:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self.rows[i]
                self.endRemoveRows()
        for i, row in enumerate(rows):
            at = next((j for j in range(i, len(self.rows)) if self.rows[j]["key"] == row["key"]), -1)
            if at < 0:
                self.beginInsertRows(QModelIndex(), i, i)
                self.rows.insert(i, row)
                self.endInsertRows()
                continue
            if at != i:
                self.beginMoveRows(QModelIndex(), at, at, QModelIndex(), i)
                self.rows.insert(i, self.rows.pop(at))
                self.endMoveRows()
            if self.rows[i] != row:
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i))


def arrange(items: list[dict], hidden: set[int], expanded: set[str], icon) -> list[dict]:
    """Newest first, grouped by app; a closed group shows its newest card with the others stacked behind it."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        if item["id"] not in hidden:
            groups.setdefault(item["app"] or item["name"], []).append(item)
    blank = dict.fromkeys(Rows.ROLES, "") | {"time": 0.0, "round": False, "count": 0, "expanded": False}
    rows = []
    for app, group in groups.items():
        is_open = app in expanded
        rows.append(blank | {"key": f"group:{app}", "kind": "group", "app": app, "name": group[0]["name"] or "?", "icon": icon(group[0]["app"]),
                             "count": len(group), "expanded": is_open})
        for item in group if is_open else group[:1]:
            rows.append(blank | {"key": f"note:{item['id']}", "kind": "note", "app": app, "name": item["name"], "count": 1 if is_open else len(group),
                                 "expanded": is_open} | {k: item[k] for k in ("title", "body", "time", "logo", "round", "image")})
    return rows


class Inbox(QObject):
    changed = Signal()
    quietChanged = Signal()
    _came = Signal(object)  # from the worker: a list, None (not allowed) or a message
    _quiet_came = Signal(bool)
    _picture_came = Signal(str, str)

    def __init__(self, i18n, pictures_folder: Path, source=None, pictures=None) -> None:
        """source() makes the object that talks to Windows, on the worker thread; pictures gives apps' pictures (center.Pictures)."""
        super().__init__()
        self.i18n = i18n
        self.model = Rows()
        if source is None and sys.platform == "win32":
            from .center import Windows as source
        self._source = source
        if pictures is None:
            from .center import Pictures

            pictures = Pictures(pictures_folder, lambda app, url: self._picture_came.emit(app, url))
        self._pictures = pictures
        self._icons: dict[str, str] = {}
        self._items: list[dict] = []
        self._ids: list[int] | None = None
        self._hidden: dict[int, float] = {}
        self._expanded: set[str] = set()
        self._message = ""
        self._read = False
        self._quiet = False
        self._open = False
        self._stopped = False
        self._windows = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._ready = threading.Event()
        self._came.connect(self._take)
        self._quiet_came.connect(self._take_quiet)
        self._picture_came.connect(self._take_picture)
        self._thread = threading.Thread(target=self._run, daemon=True, name="Nuntium")
        self._thread.start()

    # --- the worker ---
    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._main())
        finally:
            self._loop.close()

    async def _main(self) -> None:
        self._wake = asyncio.Event()
        self._ready.set()
        failed = False
        while not self._stopped:
            try:
                if self._windows is None:
                    if self._source is None:
                        raise ImportError("no notification centre here")
                    self._windows = self._source()
                ids = await self._windows.ids()
                if ids is None:
                    self._came.emit(None)
                elif ids != self._ids or not self._read:
                    self._ids = ids
                    self._came.emit(await self._windows.read())
                if hasattr(self._windows, "quiet"):  # the bell shows it too, so also while the panel is closed
                    self._quiet_came.emit(bool(self._windows.quiet()))
                failed = False
            except ImportError as error:
                if not failed:
                    failed = True
                    log.warning("Notifications cannot be read: %s", error)
                    self._came.emit(self.i18n.text("cannot_read"))
            except Exception as error:  # noqa: BLE001  (the worker must keep running)
                if not failed:
                    failed = True
                    log.warning("Could not read the notifications: %s: %s", type(error).__name__, error)
                    self._came.emit(self.i18n.text("cannot_read"))
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), OPEN_EVERY if self._open else CLOSED_EVERY)
            except TimeoutError:
                pass

    def _send(self, job) -> None:
        """Runs job() (a coroutine function) on the worker, then looks again at once."""
        async def run() -> None:
            try:
                await job()
            except Exception as error:  # noqa: BLE001  (the worker must keep running)
                log.warning("A notification job failed: %s: %s", type(error).__name__, error)
            self._ids = None  # look again, whatever changed
            await asyncio.sleep(0.15)
            self._wake.set()

        if self._windows is not None and self._loop is not None and not self._stopped:
            asyncio.run_coroutine_threadsafe(run(), self._loop)

    def _poke(self) -> None:
        if self._loop is not None and self._wake is not None and not self._stopped:
            self._loop.call_soon_threadsafe(self._wake.set)

    def set_open(self, is_open: bool) -> None:
        self._ready.wait(1)
        self._open = is_open
        if is_open:
            self._expanded.clear()
            self._arrange()
            self._poke()

    def stop(self) -> None:
        self._stopped = True
        self._poke()
        self._pictures.stop()

    # --- what came ---
    def _take(self, came) -> None:
        self._read = True
        if isinstance(came, str):
            self._message, self._items = came, []
        elif came is None:
            self._message, self._items = self.i18n.text("not_allowed"), []
        else:
            self._message, self._items = "", came
        self._arrange()

    def _take_quiet(self, on: bool) -> None:
        if on != self._quiet:
            self._quiet = on
            self.quietChanged.emit()

    def _take_picture(self, app: str, url: str) -> None:
        self._icons[app] = url
        self._arrange()

    def _icon(self, app: str) -> str:
        if app not in self._icons:
            url = self._pictures.url(app)
            if not url:
                return ""
            self._icons[app] = url
        return self._icons[app]

    def _visible(self) -> list[dict]:
        return [i for i in self._items if i["id"] not in self._hidden]

    def _arrange(self) -> None:
        now = time.monotonic()
        self._hidden = {i: t for i, t in self._hidden.items() if now - t < HIDDEN_FOR}
        self.model.apply(arrange(self._items, set(self._hidden), self._expanded, self._icon))
        self.changed.emit()

    def _hide(self, items: list[dict]) -> list[int]:
        now = time.monotonic()
        self._hidden.update({i["id"]: now for i in items})
        self._arrange()
        QTimer.singleShot(int(HIDDEN_FOR * 1000) + 100, self, self._arrange)  # if Windows kept one, it comes back
        return [i["id"] for i in items]

    def _find(self, key: str) -> dict | None:
        return next((i for i in self._items if f"note:{i['id']}" == key), None)

    # --- for QML ---
    @Property(QObject, constant=True)
    def rows(self):
        return self.model

    @Property(int, notify=changed)
    def count(self):
        return len(self._visible())

    @Property(str, notify=changed)
    def message(self):
        return self._message

    @Property(bool, notify=changed)
    def ready(self):
        return self._read

    @Property(bool, notify=quietChanged)
    def quiet(self):
        return self._quiet

    @Slot(bool)
    def setQuiet(self, on: bool) -> None:
        self._take_quiet(on)

        async def job() -> None:
            self._windows.set_quiet(on)
            self._quiet_came.emit(bool(self._windows.quiet()))

        if hasattr(self._windows, "set_quiet"):
            self._send(job)

    @Slot(str)
    def toggleGroup(self, app: str) -> None:
        self._expanded ^= {app}
        self._arrange()

    @Slot(str)
    def remove(self, key: str) -> None:
        """One notification; on a closed group's top card only that one."""
        item = self._find(key)
        if item:
            ids = self._hide([item])
            self._send(lambda: self._windows.remove(ids))

    @Slot(str)
    def removeGroup(self, app: str) -> None:
        group = [i for i in self._items if (i["app"] or i["name"]) == app]
        ids = self._hide(group)
        self._send(lambda: self._windows.clear({i["app"] for i in group}, ids))

    @Slot()
    def clear(self) -> None:
        every = list(self._items)
        ids = self._hide(every)
        self._send(lambda: self._windows.clear({i["app"] for i in every}, ids))

    @Slot(str)
    def open(self, key: str) -> None:
        """Hands the notification to its app, then takes it away, as Windows does."""
        item = self._find(key)
        if not item:
            return
        self._hide([item])

        async def job() -> None:
            if self._windows.open(item):
                await self._windows.remove([item["id"]])

        self._send(job)
