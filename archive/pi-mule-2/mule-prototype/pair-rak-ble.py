"""One bounded, target-scoped BlueZ pairing attempt; no firmware changes.

Uses the already installed dbus_fast. Leave adapter power and rfkill restoration
to the caller. This temporary prototype helper is not production configuration.
"""

import asyncio
import sys

from bleak import BleakScanner
from dbus_fast import BusType, DBusError
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, method


TARGET_NAME = "Meshtastic_b0c8"
AGENT_PATH = "/fml/prototype/pairing_agent"
MESH_UUID = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"


class PairingAgent(ServiceInterface):
    def __init__(self, target_path):
        super().__init__("org.bluez.Agent1")
        self.target_path = target_path
        self.supplied = False

    def factory_passkey(self, device):
        if device != self.target_path or self.supplied:
            raise DBusError("org.bluez.Error.Rejected", "Outside single pairing attempt")
        self.supplied = True
        print("Factory passkey requested once", flush=True)
        # Official default, not a captured device secret:
        # https://meshtastic.org/docs/configuration/radio/bluetooth/
        # "If your pairing mode is set to FIXED_PIN, the default value is 123456."
        # Configured radios may use another value; no alternatives are tried.
        return 123456

    @method()
    def RequestPasskey(self, device: "o") -> "u":
        return self.factory_passkey(device)

    @method()
    def RequestPinCode(self, device: "o") -> "s":
        return str(self.factory_passkey(device))

    @method()
    def RequestConfirmation(self, device: "o", passkey: "u"):
        raise DBusError("org.bluez.Error.Rejected", "Confirmation not authorized")

    @method()
    def RequestAuthorization(self, device: "o"):
        raise DBusError("org.bluez.Error.Rejected", "Incoming pairing not authorized")

    @method()
    def AuthorizeService(self, device: "o", uuid: "s"):
        if device != self.target_path or uuid.lower() != MESH_UUID:
            raise DBusError("org.bluez.Error.Rejected", "Service not authorized")

    @method()
    def Cancel(self):
        print("Pairing request cancelled", flush=True)

    @method()
    def Release(self):
        pass


async def main():
    print("Refreshing the candidate radio's BLE advertisement", flush=True)
    discovered = await BleakScanner.find_device_by_filter(
        lambda device, advertisement: device.name == TARGET_NAME
        or advertisement.local_name == TARGET_NAME,
        timeout=10,
    )
    if discovered is None:
        raise RuntimeError("Identified radio is not advertising during this attempt")
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    registered = False
    manager = None
    try:
        root = bus.get_proxy_object("org.bluez", "/", await bus.introspect("org.bluez", "/"))
        objects = await root.get_interface("org.freedesktop.DBus.ObjectManager").call_get_managed_objects()
        matches = [
            path for path, interfaces in objects.items()
            if interfaces.get("org.bluez.Device1", {}).get("Address") is not None
            and interfaces["org.bluez.Device1"]["Address"].value.lower()
            == discovered.address.lower()
        ]
        if len(matches) != 1:
            raise RuntimeError("Identified radio is not uniquely present; scan first")
        target = matches[0]
        proxy = bus.get_proxy_object("org.bluez", target, await bus.introspect("org.bluez", target))
        device = proxy.get_interface("org.bluez.Device1")
        properties = proxy.get_interface("org.freedesktop.DBus.Properties")
        before = await properties.call_get_all("org.bluez.Device1")
        print("Before: paired=" + str(before["Paired"].value)
              + ", connected=" + str(before["Connected"].value)
              + ", services_resolved=" + str(before["ServicesResolved"].value), flush=True)
        if before["Paired"].value:
            print("Identified radio already paired; no new attempt made", flush=True)
            return 0
        manager_proxy = bus.get_proxy_object(
            "org.bluez", "/org/bluez", await bus.introspect("org.bluez", "/org/bluez")
        )
        manager = manager_proxy.get_interface("org.bluez.AgentManager1")
        agent = PairingAgent(target)
        bus.export(AGENT_PATH, agent)
        # Agent belongs to this application's Pair call; it is not the system default.
        await manager.call_register_agent(AGENT_PATH, "KeyboardOnly")
        registered = True
        print("Clearing only the identified radio's pending connection", flush=True)
        try:
            await asyncio.wait_for(device.call_cancel_pairing(), timeout=5)
        except DBusError as error:
            print("Cancel pending pairing: " + error.type, flush=True)
        try:
            await asyncio.wait_for(device.call_disconnect(), timeout=5)
        except DBusError as error:
            print("Disconnect target: " + error.type, flush=True)
        # BlueZ Pair connects and retrieves services itself. Do not force an
        # unauthenticated Connect to finish before it can request a passkey.
        # https://bluez.readthedocs.io/en/latest/device-api/
        # "This method will connect to the remote device, initiate pairing"
        print("Starting one identified-radio pairing attempt", flush=True)
        try:
            await asyncio.wait_for(device.call_pair(), timeout=30)
        except DBusError:
            status = await asyncio.wait_for(properties.call_get_all("org.bluez.Device1"), 5)
            print("After failure: connected=" + str(status["Connected"].value)
                  + ", services_resolved=" + str(status["ServicesResolved"].value), flush=True)
            raise
        except asyncio.TimeoutError:
            try:
                await asyncio.wait_for(device.call_cancel_pairing(), timeout=5)
            except (DBusError, asyncio.TimeoutError):
                pass
            print("Pairing timed out and cancellation requested", flush=True)
            return 2
        after = await properties.call_get_all("org.bluez.Device1")
        paired = bool(after["Paired"].value)
        print("Pairing result: paired=" + str(paired), flush=True)
        return 0 if paired else 3
    finally:
        if registered:
            try:
                await asyncio.wait_for(manager.call_unregister_agent(AGENT_PATH), timeout=5)
            except (DBusError, asyncio.TimeoutError):
                pass
        bus.disconnect()


if __name__ == "__main__":
    try:
        result = asyncio.run(asyncio.wait_for(main(), timeout=65))
    except DBusError as error:
        print("Pairing failed: " + error.type, flush=True)
        result = 3
    except asyncio.TimeoutError:
        print("Pairing helper exceeded its total time limit", flush=True)
        result = 2
    except Exception as error:
        print("Pairing helper failed: " + type(error).__name__ + ": " + str(error)[:160], flush=True)
        result = 3
    sys.exit(result)
