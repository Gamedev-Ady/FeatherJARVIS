import os
import sys

SYSTEM_SITE_PACKAGES = "/usr/lib64/python3.14/site-packages"
if SYSTEM_SITE_PACKAGES not in sys.path:
    sys.path.append(SYSTEM_SITE_PACKAGES)
import sys
import threading
from pathlib import Path

_system_site = Path(
    f"/usr/lib64/python{sys.version_info.major}."
    f"{sys.version_info.minor}/site-packages"
)
if _system_site.is_dir() and str(_system_site) not in sys.path:
    sys.path.append(str(_system_site))

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib


BUS_NAME = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
OBJECT_PATH = "/StatusNotifierItem"

STATES = {
    "dormant": (
        "user-offline",
        "Dormant"
    ),
    "active": (
        "user-available",
        "Active"
    ),
    "listening": (
        "audio-input-microphone",
        "Listening"
    ),
    "speaking": (
        "audio-volume-high",
        "Speaking"
    ),
}


class StatusNotifierItem(dbus.service.Object):
    def __init__(self, bus, on_activate):
        self.bus = bus
        self.on_activate = on_activate
        self.state = "dormant"

        self.bus_name = dbus.service.BusName(
            BUS_NAME,
            bus=bus,
            allow_replacement=True,
            replace_existing=True,
            do_not_queue=True
        )

        super().__init__(self.bus_name, OBJECT_PATH)

    def _properties(self):
        icon, description = STATES[self.state]

        return {
            "Category": dbus.String("Communications"),
            "Id": dbus.String("FeatherJARVIS"),
            "Title": dbus.String("FeatherJARVIS"),
            "Status": dbus.String("Active"),
            "WindowId": dbus.UInt32(0),
            "IconName": dbus.String(icon),
            "IconPixmap": dbus.Array([], signature="(iiay)"),
            "OverlayIconName": dbus.String(""),
            "OverlayIconPixmap": dbus.Array([], signature="(iiay)"),
            "AttentionIconName": dbus.String(""),
            "AttentionIconPixmap": dbus.Array([], signature="(iiay)"),
            "AttentionMovieName": dbus.String(""),
            "ToolTip": dbus.Struct((
                dbus.String(icon),
                dbus.Array([], signature="(iiay)"),
                dbus.String("FeatherJARVIS"),
                dbus.String(description)
            ), signature="sa(iiay)ss"),
            "ItemIsMenu": dbus.Boolean(False),
            "Menu": dbus.ObjectPath("/")
        }

    @dbus.service.method(
        "org.freedesktop.DBus.Properties",
        in_signature="ss",
        out_signature="v"
    )
    def Get(self, interface, name):
        if interface != "org.kde.StatusNotifierItem":
            raise dbus.exceptions.DBusException(
                "Unknown interface"
            )

        properties = self._properties()

        if name not in properties:
            raise dbus.exceptions.DBusException(
                "Unknown property"
            )

        return properties[name]

    @dbus.service.method(
        "org.freedesktop.DBus.Properties",
        in_signature="s",
        out_signature="a{sv}"
    )
    def GetAll(self, interface):
        if interface != "org.kde.StatusNotifierItem":
            return {}

        return dbus.Dictionary(
            self._properties(),
            signature="sv"
        )

    @dbus.service.method(
        "org.freedesktop.DBus.Properties",
        in_signature="ssv",
        out_signature=""
    )
    def Set(self, interface, name, value):
        raise dbus.exceptions.DBusException(
            "StatusNotifierItem properties are read-only"
        )

    @dbus.service.method(
        "org.kde.StatusNotifierItem",
        in_signature="ii",
        out_signature=""
    )
    def Activate(self, x, y):
        self.on_activate()

    @dbus.service.method(
        "org.kde.StatusNotifierItem",
        in_signature="ii",
        out_signature=""
    )
    def SecondaryActivate(self, x, y):
        self.on_activate()

    @dbus.service.method(
        "org.kde.StatusNotifierItem",
        in_signature="ii",
        out_signature=""
    )
    def ContextMenu(self, x, y):
        pass

    @dbus.service.signal(
        "org.kde.StatusNotifierItem",
        signature=""
    )
    def NewIcon(self):
        pass

    @dbus.service.signal(
        "org.kde.StatusNotifierItem",
        signature=""
    )
    def NewToolTip(self):
        pass

    @dbus.service.signal(
        "org.kde.StatusNotifierItem",
        signature="s"
    )
    def NewStatus(self, status):
        pass

    def update_state(self, state):
        if state not in STATES or state == self.state:
            return

        self.state = state
        self.NewIcon()
        self.NewToolTip()


class TrayIcon:
    def __init__(self, on_activate):
        self.on_activate = on_activate
        self.loop = None
        self.item = None
        self.ready = threading.Event()
        self.thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="JARVIS-System-Tray"
        )

    def start(self):
        self.thread.start()

    def _run(self):
        try:
            DBusGMainLoop(set_as_default=True)

            bus = dbus.SessionBus()
            self.loop = GLib.MainLoop()

            self.item = StatusNotifierItem(
                bus,
                self.on_activate
            )

            watcher = bus.get_object(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher"
            )

            interface = dbus.Interface(
                watcher,
                "org.kde.StatusNotifierWatcher"
            )

            interface.RegisterStatusNotifierItem(BUS_NAME)

            self.ready.set()
            print("[JARVIS] KDE system tray registered.")

            self.loop.run()

        except Exception as error:
            self.ready.set()
            print(f"[JARVIS] Tray error: {error}")

    def set_state(self, state):
        if not self.thread.is_alive():
            return

        if self.loop is None:
            return

        GLib.idle_add(
            self._update_state,
            state
        )

    def _update_state(self, state):
        if self.item:
            self.item.update_state(state)

        return GLib.SOURCE_REMOVE

    def stop(self):
        if self.loop:
            GLib.idle_add(self.loop.quit)
