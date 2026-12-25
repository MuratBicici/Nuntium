"""Nuntium without the screen and without Windows' notification centre."""

import json
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from iumkit.manifest import Manifest
from PySide6.QtCore import QCoreApplication, QRect
from PySide6.QtGui import QImage

sys.path.insert(0, str(Path(__file__).parent))
from fake import FakeCenter, NoPictures, note

from nuntium.center import image_of, match, may_launch, png, texts
from nuntium.inbox import Inbox, Rows, arrange
from nuntium.main import HERE, place

app = QCoreApplication.instance() or QCoreApplication([])
I18N = SimpleNamespace(text=lambda key, **values: key)


def wait_for(test, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if test():
            return True
        time.sleep(0.01)
    return False


def inbox_with(center):
    return Inbox(I18N, Path("unused"), source=lambda: center, pictures=NoPictures())


def test_toasts_are_read_and_paired_by_their_texts():
    first = ET.fromstring('<toast launch="a"><visual><binding template="ToastGeneric"><text>Kaan</text><text>akşam?</text>'
                          '<text placement="attribution">via x</text><image placement="appLogoOverride" src="C:/a.png" hint-crop="circle"/>'
                          '<image src="C:/big.png"/></binding></visual></toast>')
    second = ET.fromstring('<toast launch="b"><visual><binding template="ToastGeneric"><text>Kaan</text><text>akşam?</text></binding></visual></toast>')
    old = ET.fromstring('<toast><visual><binding template="ToastImageAndText02"><image src="logo.png"/><text>Eski</text></binding></visual></toast>')
    assert texts(first) == ["Kaan", "akşam?"]
    assert image_of(first, "appLogoOverride").get("hint-crop") == "circle" and image_of(first, None).get("src") == "C:/big.png"
    assert image_of(old, "appLogoOverride").get("src") == "logo.png" and image_of(old, None) is None
    history = [first, second]
    assert match(history, ["Kaan", "akşam?"]).get("launch") == "a"  # twins pair off in order
    assert match(history, ["Kaan", "akşam?"]).get("launch") == "b" and match(history, ["Kaan", "akşam?"]) is None


def test_only_protocol_links_are_launched():
    assert may_launch("protocol", "https://example.com") and may_launch("protocol", "ms-settings:privacy")
    assert not may_launch("protocol", "file:///C:/x.exe") and not may_launch("protocol", "C:\\x.exe") and not may_launch("foreground", "https://x")


def test_pictures_are_written_as_png():
    # two pixels, premultiplied BGRA: opaque red and half-transparent green
    data = png(bytes([0, 0, 255, 255, 0, 64, 0, 128]), 2, 1)
    image = QImage.fromData(data, "PNG")
    assert image.width() == 2 and image.pixelColor(0, 0).red() == 255 and image.pixelColor(1, 0).alpha() == 128
    assert 126 <= image.pixelColor(1, 0).green() <= 128  # straight alpha again
    opaque = QImage.fromData(png(bytes([10, 20, 30, 0]), 1, 1), "PNG")  # no alpha at all: opaque
    assert opaque.pixelColor(0, 0).alpha() == 255


def test_notifications_are_grouped_by_app():
    items = [note(1, "D", "Discord", "Kaan", ago=10), note(2, "S", "Steam", "Done", ago=20), note(3, "D", "Discord", "Kaan", "AE2", ago=30)]
    rows = arrange(items, set(), set(), NoPictures({"D": "d"}).url)
    assert [(r["key"], r["count"]) for r in rows] == [("group:D", 2), ("note:1", 2), ("group:S", 1), ("note:2", 1)]
    assert rows[0]["icon"] == "d"
    rows = arrange(items, {1}, {"D"}, lambda a: "")
    assert [r["key"] for r in rows] == ["group:S", "note:2", "group:D", "note:3"]  # the newest one left decides the order
    assert all(r["expanded"] for r in rows[2:]) and rows[3]["count"] == 1


def test_rows_move_in_place():
    model = Rows()
    blank = dict.fromkeys(Rows.ROLES, "")
    events = []
    model.rowsInserted.connect(lambda *_: events.append("in"))
    model.rowsRemoved.connect(lambda *_: events.append("out"))
    model.rowsMoved.connect(lambda *_: events.append("move"))
    model.apply([blank | {"key": k} for k in "abc"])
    events.clear()
    model.apply([blank | {"key": k} for k in "cad"])
    assert [r["key"] for r in model.rows] == ["c", "a", "d"]
    assert events.count("out") == 1 and events.count("in") == 1 and events.count("move") == 1


def test_the_inbox_reads_removes_opens_and_clears():
    center = FakeCenter([note(1, "D", "Discord", "Kaan", ago=10), note(2, "S", "Steam", "Done", ago=20), note(3, "D", "Discord", "x", ago=30)])
    inbox = inbox_with(center)
    try:
        assert wait_for(lambda: inbox.ready and inbox.count == 3)
        inbox.remove("note:1")
        assert inbox.count == 2  # at once, before Windows answers
        assert wait_for(lambda: ("remove", [1]) in center.done)
        inbox.open("note:2")
        assert wait_for(lambda: ("open", 2) in center.done and ("remove", [2]) in center.done)
        inbox.removeGroup("D")
        assert wait_for(lambda: ("clear", ["D"]) in center.done and not center.items)
        assert wait_for(lambda: inbox.count == 0)
    finally:
        inbox.stop()


def test_new_notifications_come_in_while_closed():
    center = FakeCenter()
    inbox = inbox_with(center)
    try:
        assert wait_for(lambda: inbox.ready)
        center.items.append(note(7, "W", "WhatsApp", "Merhaba"))
        assert wait_for(lambda: inbox.count == 1, seconds=8)
    finally:
        inbox.stop()


def test_do_not_disturb():
    center = FakeCenter()
    inbox = inbox_with(center)
    try:
        assert wait_for(lambda: inbox.ready)
        inbox.set_open(True)
        inbox.setQuiet(True)
        assert inbox.quiet and wait_for(lambda: center.quiet_on)
        center.quiet_on = False  # changed in Windows' own settings
        assert wait_for(lambda: not inbox.quiet)
    finally:
        inbox.stop()


def test_what_is_said_when_reading_is_not_possible():
    center = FakeCenter()
    center.allowed = False
    inbox = inbox_with(center)
    broken = FakeCenter()
    broken.fails = True
    other = inbox_with(broken)
    try:
        assert wait_for(lambda: inbox.message == "not_allowed" and inbox.count == 0)
        assert wait_for(lambda: other.message == "cannot_read")
    finally:
        inbox.stop()
        other.stop()


def test_panel_along_the_right_edge():
    area, properties = place(QRect(0, 36, 1707, 1031))
    assert area == QRect(1707 - 440, 36, 440, 1031) and properties == {"fromLeft": False}
    bell = QRect(200, 4, 40, 28)
    assert place(QRect(0, 36, 1707, 1031), bell) == (QRect(0, 36, 440, 1031), {"fromLeft": True})
    assert place(QRect(0, 36, 1707, 1031), bell.translated(1200, 0))[1] == {"fromLeft": False}


def test_every_text_exists_in_every_language():
    languages = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (HERE / "lang").glob("*.json")}
    keys = set(languages["en"])
    assert all(set(texts) == keys for texts in languages.values())
    qml = "".join(p.read_text(encoding="utf-8") for p in (HERE / "qml").glob("*.qml"))
    python = (HERE / "inbox.py").read_text(encoding="utf-8")
    assert {k for k in keys - {"_name", "tray_open", "place_left", "place_center", "place_right"} if f"t.{k}" not in qml and f'"{k}"' not in python} == set()


def test_manifest():
    manifest = Manifest.load(HERE / "module.json")
    assert manifest.entry == "nuntium.main:Nuntium" and (HERE / manifest.icon).is_file()
