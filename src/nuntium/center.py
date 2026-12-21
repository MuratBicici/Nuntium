"""The Windows side: reads the notification centre, removes from it, hands a clicked notification to its app, Do Not Disturb, app pictures.

Every call here runs on a worker thread, never on Qt's. The ways Windows is asked follow YASB (see THIRD_PARTY.md); the code is ours.
"""

import ctypes
import hashlib
import logging
import os
import re
import struct
import sys
import threading
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path
from typing import ClassVar
from urllib.parse import unquote, urlparse

log = logging.getLogger("nuntium")
_com_lock = threading.Lock()


def com(sta: bool = False) -> None:
    """Opens COM on the calling thread. comtypes sets up only the thread that imports it first, with the flags it finds then."""
    with _com_lock:
        first = "comtypes" not in sys.modules
        if first:
            sys.coinit_flags = 2 if sta else 0
        import comtypes

        if not first:
            comtypes.CoInitializeEx(2 if sta else 0)


# --- the raw toast ---
def texts(toast: ET.Element) -> list[str]:
    return [t for e in toast.findall("visual/binding/text") if e.get("placement") != "attribution" and (t := (e.text or "").strip())]


def image_of(toast: ET.Element, placement: str | None) -> ET.Element | None:
    binding = toast.find("visual/binding")
    if binding is None:
        return None
    if binding.get("template", "").startswith("ToastImageAndText"):  # the old templates have one picture: the logo
        return binding.find("image") if placement == "appLogoOverride" else None
    return next((i for i in binding.findall("image") if i.get("placement") == placement), None)


def match(toasts: list[ET.Element], wanted: list[str]) -> ET.Element | None:
    """The history has no ids: a toast is found by its texts. A found one is taken out, so twins pair off in order."""
    for i, toast in enumerate(toasts):
        if texts(toast) == wanted:
            return toasts.pop(i)
    return None


def may_launch(kind: str, launch: str) -> bool:
    """A protocol link the app asked for; a file: path chosen by the sender is not opened."""
    return kind == "protocol" and bool(re.match(r"[A-Za-z][A-Za-z0-9+.-]+:", launch)) and not launch.lower().startswith("file:")


class Windows:
    """The notification centre of the signed-in user. Made on the worker thread that uses it."""

    def __init__(self) -> None:
        com()
        from winrt.windows.ui.notifications import management

        self.allowed = management.UserNotificationListenerAccessStatus.ALLOWED
        self.listener = management.UserNotificationListener.current
        self._apps: dict[int, tuple[str, str, str]] = {}  # notification id -> (app id, app name, package family)
        self._activators: dict[str, str] = {}
        self._shortcuts: dict[str, str] | None = None
        self._asked = False

    async def ids(self) -> list[int] | None:
        """Only the ids, newest first: cheap enough to ask every few seconds. None: Windows does not allow it."""
        from winrt.windows.ui.notifications import NotificationKinds

        if not self._asked:
            self._asked = True
            await self.listener.request_access_async()
        if self.listener.get_access_status() != self.allowed:
            return None
        found = await self.listener.get_notifications_async(NotificationKinds.TOAST)
        return [n.id for n in sorted(found, key=lambda n: n.creation_time, reverse=True)]

    async def read(self) -> list[dict] | None:
        """Every notification with its texts and pictures, newest first. None: Windows does not allow it."""
        from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds, ToastNotificationManager

        if await self.ids() is None:
            return None
        raw = sorted(await self.listener.get_notifications_async(NotificationKinds.TOAST), key=lambda n: n.creation_time, reverse=True)
        apps = {}
        for n in raw:
            if n.id not in self._apps:
                try:
                    info = n.app_info
                    self._apps[n.id] = (info.app_user_model_id or "", info.display_info.display_name or "", info.package_family_name or "")
                except Exception:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                    self._apps[n.id] = ("", "", "")
            apps[n.id] = self._apps[n.id]
        self._apps = apps
        counts, history, result = Counter(a[0] for a in apps.values()), {}, []
        for n in raw:
            app, name, family = apps[n.id]
            try:
                binding = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
                lines = [t for e in binding.get_text_elements() if (t := (e.text or "").strip())]
            except Exception:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                lines = []
            if app not in history:
                history[app] = []
                try:
                    for toast in ToastNotificationManager.history.get_history_with_id(app) if app else []:
                        if len(history[app]) >= counts[app]:
                            break
                        try:
                            history[app].append(ET.fromstring(toast.content.get_xml()))
                        except (OSError, ET.ParseError):
                            continue
                except Exception as error:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                    log.debug("Could not read the history of %s: %s", app, error)
            toast = match(history[app], lines)
            toast = ET.Element("toast") if toast is None else toast
            logo, hero = image_of(toast, "appLogoOverride"), image_of(toast, "hero")
            result.append({
                "id": n.id, "app": app, "name": name, "title": lines[0] if lines else name, "body": "\n".join(lines[1:]),
                "time": n.creation_time.timestamp(), "launch": toast.get("launch", ""), "kind": toast.get("activationType", "foreground"),
                "logo": self._picture(logo, app, family), "round": logo is not None and logo.get("hint-crop") == "circle",
                "image": self._picture(hero if hero is not None else image_of(toast, None), app, family),
            })
        return result

    @staticmethod
    def _installed(app: str) -> Path | None:
        try:
            from winrt.windows.applicationmodel import AppInfo

            path = AppInfo.get_from_app_user_model_id(app).package.installed_path
            return Path(path) if path else None
        except Exception:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
            return None

    def _picture(self, element: ET.Element | None, app: str, family: str) -> str:
        """Only a file on this computer, inside the folder it belongs to: no pictures from the internet or from network shares."""
        if element is None:
            return ""
        source = element.get("src", "").strip()
        url = urlparse(source)
        relative, scheme, root = unquote(url.path).lstrip("/"), url.scheme.lower(), None
        if scheme == "file" and not url.netloc:
            path = Path(relative)
        elif len(scheme) == 1:  # C:\...
            path = Path(source)
        elif scheme == "ms-appx" and family and (root := self._installed(app)):
            path = root / relative
        elif scheme == "ms-appdata" and family and relative.lower().startswith("local/"):
            root = Path(os.environ.get("LOCALAPPDATA", ""), "Packages", family, "LocalState")
            path = root / relative[6:]
        elif scheme in ("http", "https"):  # the copy Windows downloaded to draw its own banner
            root = Path(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Notifications", "wpnidm")
            path = Path(self._downloaded(source))
        else:
            return ""
        if not path.is_absolute() or path.drive.startswith(("\\\\", "//")):
            return ""
        try:
            path = path.resolve()
            if root is not None and not path.is_relative_to(root.resolve()):
                return ""
            return path.as_uri() if path.is_file() else ""
        except (OSError, ValueError):
            return ""

    @staticmethod
    def _downloaded(url: str) -> str:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\PushNotifications\wpnidm") as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as entry:
                        if str(winreg.QueryValueEx(entry, "Url")[0]).removeprefix("wpnidm:") == url:
                            return str(winreg.QueryValueEx(entry, "LocalPath")[0])
        except OSError:
            pass
        return ""

    async def remove(self, ids: list[int]) -> None:
        for i in ids:
            try:
                self.listener.remove_notification(i)
            except Exception as error:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                log.debug("Could not remove a notification: %s", error)

    async def clear(self, apps: set[str], ids: list[int]) -> None:
        from winrt.windows.ui.notifications import ToastNotificationManager

        for app in apps - {""}:
            try:
                ToastNotificationManager.history.clear_with_id(app)
            except Exception as error:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                log.debug("Could not clear %s: %s", app, error)
        await self.remove(ids)

    # --- opening ---
    def open(self, item: dict) -> bool:
        ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY: the app may come to the front
        if item["kind"] == "protocol":
            if may_launch(item["kind"], item["launch"]):
                os.startfile(item["launch"])
                return True
        elif item["kind"] in ("foreground", "background") and self._activate(item["app"], item["launch"]):
            return True
        if item["app"]:  # at least the app
            os.startfile("shell:AppsFolder\\" + item["app"])
            return True
        return False

    def _activate(self, app: str, launch: str) -> bool:
        """Calls the class the app registered for clicks on its notifications, as Windows does."""
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT

        if app not in self._activators:
            self._activators[app] = self._activator(app)
        if not self._activators[app]:
            return False

        class INotificationActivationCallback(comtypes.IUnknown):
            _iid_ = GUID("{53E31837-6600-4A81-9395-75CFFE746F94}")
            _methods_: ClassVar[list] = [COMMETHOD([], HRESULT, "Activate", (["in"], ctypes.c_wchar_p, "app"), (["in"], ctypes.c_wchar_p, "arguments"),
                                   (["in"], ctypes.c_void_p, "data"), (["in"], ctypes.c_ulong, "count"))]

        try:
            callback = comtypes.CoCreateInstance(GUID(self._activators[app]), INotificationActivationCallback, comtypes.CLSCTX_LOCAL_SERVER)
            callback.Activate(app, launch, None, 0)
            return True
        except (OSError, comtypes.COMError) as error:
            log.info("%s did not take its notification, opening the app: %s", app, error)
            return False

    def _activator(self, app: str) -> str:
        """From the registry, from a Start menu shortcut, or from the package's manifest."""
        import winreg

        if not app:
            return ""
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"AppUserModelId\\{app}") as key:
                return str(winreg.QueryValueEx(key, "CustomActivator")[0])
        except OSError:
            pass
        if self._shortcuts is None:
            self._shortcuts = start_menu_activators()
        if app in self._shortcuts:
            return self._shortcuts[app]
        entry = app.partition("!")[2]
        root = self._installed(app) if entry else None
        if root:
            try:
                for a in ET.parse(root / "AppxManifest.xml").getroot().iterfind("{*}Applications/{*}Application"):
                    if a.get("Id") == entry:
                        e = a.find("{*}Extensions/{*}Extension/{*}ToastNotificationActivation")
                        return "{" + e.get("ToastActivatorCLSID", "").strip("{}") + "}" if e is not None else ""
            except (OSError, ET.ParseError):
                pass
        return ""

    # --- Do Not Disturb ---
    def _quiet_hours(self):
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT

        class IQuietHoursSettings(comtypes.IUnknown):
            _iid_ = GUID("{6BFF4732-81EC-4FFB-AE67-B6C1BC29631F}")
            _methods_: ClassVar[list] = [COMMETHOD([], HRESULT, "get_UserSelectedProfile", (["out"], ctypes.POINTER(ctypes.c_void_p), "profile")),
                         COMMETHOD([], HRESULT, "put_UserSelectedProfile", (["in"], ctypes.c_wchar_p, "profile"))]

        return comtypes.CoCreateInstance(GUID("{F53321FA-34F8-4B7F-B9A3-361877CB94CF}"), IQuietHoursSettings, comtypes.CLSCTX_LOCAL_SERVER)

    def quiet(self) -> bool:
        text = self._quiet_hours().get_UserSelectedProfile()
        if not text:
            return False
        free = ctypes.windll.ole32.CoTaskMemFree
        free.argtypes, free.restype = [ctypes.c_void_p], None
        try:
            return not ctypes.wstring_at(text).endswith("Unrestricted")
        finally:
            free(text)

    def set_quiet(self, on: bool) -> None:
        self._quiet_hours().put_UserSelectedProfile("Microsoft.QuietHoursProfile." + ("PriorityOnly" if on else "Unrestricted"))


def start_menu_activators() -> dict[str, str]:
    """{app id: notification class} from the Start menu's shortcuts, as Windows itself finds them for desktop programs."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", ctypes.c_ulong)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("p", ctypes.c_void_p), ("q", ctypes.c_void_p)]

    class IPropertyStore(comtypes.IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_: ClassVar[list] = [COMMETHOD([], HRESULT, "GetCount", (["out"], ctypes.POINTER(ctypes.c_ulong), "count")),
                     COMMETHOD([], HRESULT, "GetAt", (["in"], ctypes.c_ulong, "i"), (["out"], ctypes.POINTER(PROPERTYKEY), "key")),
                     COMMETHOD([], HRESULT, "GetValue", (["in"], ctypes.POINTER(PROPERTYKEY), "key"), (["out"], ctypes.POINTER(PROPVARIANT), "value"))]

    store_of = ctypes.WinDLL("shell32").SHGetPropertyStoreFromParsingName
    store_of.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.POINTER(IPropertyStore))]
    store_of.restype = ctypes.c_long
    clear = ctypes.WinDLL("ole32").PropVariantClear
    clear.argtypes = [ctypes.c_void_p]
    app_keys = GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")  # PKEY_AppUserModel_ID is 5, PKEY_AppUserModel_ToastActivatorCLSID is 26
    found = {}
    for root in (os.environ.get("APPDATA", ""), os.environ.get("PROGRAMDATA", "")):
        for link in Path(root, "Microsoft", "Windows", "Start Menu", "Programs").rglob("*.lnk"):
            store = ctypes.POINTER(IPropertyStore)()
            if store_of(str(link), None, 0, ctypes.byref(IPropertyStore._iid_), ctypes.byref(store)) or not store:
                continue
            try:
                app, activator = store.GetValue(PROPERTYKEY(app_keys, 5)), store.GetValue(PROPERTYKEY(app_keys, 26))
                if app.vt == 31 and activator.vt == 72 and app.p and activator.p:  # VT_LPWSTR and VT_CLSID
                    found.setdefault(ctypes.wstring_at(app.p), str(GUID.from_buffer_copy(ctypes.string_at(activator.p, 16))))
                clear(ctypes.byref(app))
                clear(ctypes.byref(activator))
            except (OSError, comtypes.COMError):
                continue
    return found


class Pictures:
    """An app's picture by its id, as the Start menu shows it, saved as PNG once. The shell wants its own single-threaded thread."""

    def __init__(self, folder: Path, done) -> None:
        self.folder, self.done = folder, done  # done(app id, file url) is called on this class's thread
        self._wanted: list[str] = []
        self._asked: set[str] = set()
        self._wake = threading.Event()
        self._stopped = False
        self._thread: threading.Thread | None = None

    def path(self, app: str) -> Path:
        return self.folder / (hashlib.sha1(app.encode("utf-8")).hexdigest()[:16] + ".png")

    def url(self, app: str) -> str:
        """The picture's address if it is there; otherwise it is made and done() says when."""
        if not app:
            return ""
        path = self.path(app)
        if path.is_file():
            return path.as_uri()
        if app not in self._asked and sys.platform == "win32":
            self._asked.add(app)
            self._wanted.append(app)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="Nuntium pictures")
                self._thread.start()
            self._wake.set()
        return ""

    def stop(self) -> None:
        self._stopped = True
        self._wake.set()

    def _run(self) -> None:
        com(sta=True)
        self.folder.mkdir(parents=True, exist_ok=True)
        while not self._stopped:
            self._wake.wait()
            self._wake.clear()
            while self._wanted and not self._stopped:
                app = self._wanted.pop(0)
                try:
                    data = shell_picture("shell:AppsFolder\\" + app)
                    if data:
                        self.path(app).write_bytes(png(*data))
                        self.done(app, self.path(app).as_uri())
                except Exception as error:  # noqa: BLE001  (Windows may fail here in many ways; one notification must not stop the rest)
                    log.debug("No picture for %s: %s", app, error)


def png(bgra: bytes, width: int, height: int) -> bytes:
    """Premultiplied BGRA rows, top first, to a PNG (straight alpha). No alpha at all means opaque. Qt is not used on this thread."""
    rgba = bytearray(len(bgra))
    opaque = not any(bgra[3::4])
    for i in range(0, len(bgra), 4):
        b, g, r, a = bgra[i:i + 4]
        if opaque:
            a = 255
        elif 0 < a < 255:
            r, g, b = (min(255, c * 255 // a) for c in (r, g, b))
        rgba[i:i + 4] = (r, g, b, a)
    rows = b"".join(b"\0" + bytes(rgba[y * width * 4:(y + 1) * width * 4]) for y in range(height))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def shell_picture(name: str, size: int = 64) -> tuple[bytes, int, int] | None:
    """BGRA pixels of a shell item's icon (IShellItemImageFactory), or None."""
    from ctypes import wintypes as w

    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

    class IShellItemImageFactory(comtypes.IUnknown):
        _iid_ = GUID("{BCC18B79-BA16-442F-80C4-8A59C30C463B}")
        _methods_: ClassVar[list] = [COMMETHOD([], HRESULT, "GetImage", (["in"], SIZE, "size"), (["in"], ctypes.c_int, "flags"), (["out"], ctypes.POINTER(w.HBITMAP), "bitmap"))]

    class BITMAP(ctypes.Structure):
        _fields_ = [("type", ctypes.c_long), ("width", ctypes.c_long), ("height", ctypes.c_long), ("stride", ctypes.c_long),
                    ("planes", w.WORD), ("bits_per_pixel", w.WORD), ("bits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("width", ctypes.c_long), ("height", ctypes.c_long), ("planes", w.WORD), ("bit_count", w.WORD),
                    ("compression", w.DWORD), ("image_size", w.DWORD), ("x", ctypes.c_long), ("y", ctypes.c_long), ("used", w.DWORD), ("important", w.DWORD),
                    ("colors", w.DWORD * 3)]  # room for the colour table GetDIBits may write after the header

    shell, gdi, user = ctypes.WinDLL("shell32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    shell.SHCreateItemFromParsingName.argtypes = [w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.POINTER(IShellItemImageFactory))]
    shell.SHCreateItemFromParsingName.restype = ctypes.c_long
    gdi.GetObjectW.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p]
    gdi.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]
    gdi.DeleteObject.argtypes = [w.HANDLE]
    user.GetDC.argtypes, user.GetDC.restype = [w.HWND], w.HDC
    user.ReleaseDC.argtypes = [w.HWND, w.HDC]
    factory = ctypes.POINTER(IShellItemImageFactory)()
    if shell.SHCreateItemFromParsingName(name, None, ctypes.byref(IShellItemImageFactory._iid_), ctypes.byref(factory)) or not factory:
        return None
    bitmap = factory.GetImage(SIZE(size, size), 4)  # SIIGBF_ICONONLY
    if not bitmap:
        return None
    dc = user.GetDC(None)
    try:
        b = BITMAP()
        if not gdi.GetObjectW(bitmap, ctypes.sizeof(b), ctypes.byref(b)) or not 0 < b.width <= 1024 or not 0 < abs(b.height) <= 1024:
            return None
        width, height = b.width, abs(b.height)
        header = BITMAPINFOHEADER(size=40, width=width, height=-height, planes=1, bit_count=32)
        pixels = ctypes.create_string_buffer(width * height * 4)
        if not gdi.GetDIBits(dc, bitmap, 0, height, pixels, ctypes.byref(header), 0):
            return None
        return pixels.raw, width, height
    finally:
        user.ReleaseDC(None, dc)
        gdi.DeleteObject(bitmap)
