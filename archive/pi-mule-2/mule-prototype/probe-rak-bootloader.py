"""Read-only BLE bootloader/application discrimination; draft decision id, never filed."""
import asyncio
import json
from bleak import BleakScanner

RAK_ADDRESS = '<rak4631-ble-address>'
MESH = '6ba1b218-15a8-461f-9fa8-5dcae273eafd'
DFU = {'00001530-1212-efde-1523-785feabcd123', '0000fe59-0000-1000-8000-00805f9b34fb'}

async def main():
    seen = await BleakScanner.discover(timeout=20, return_adv=True)
    candidates = []
    for device, advertisement in seen.values():
        services = {value.lower() for value in advertisement.service_uuids}
        name = advertisement.local_name or device.name or ''
        if (device.address.upper() == RAK_ADDRESS or services & (DFU | {MESH})
                or any(value in name.lower() for value in ('dfu', 'rak', 'wisblock', 'adafruit'))):
            candidates.append({'name': name, 'known_rak_address': device.address.upper() == RAK_ADDRESS,
                               'dfu_service_advertised': bool(services & DFU),
                               'meshtastic_service_advertised': MESH in services})
    print(json.dumps({'fresh_bootloader_and_application_candidates': candidates,
                      'total_advertisers': len(seen)}), flush=True)

asyncio.run(main())
