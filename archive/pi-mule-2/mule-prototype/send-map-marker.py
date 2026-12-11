"""Send one synthetic standard TAK spot marker via PyTAK (FML-ADR-033).

Reference format: https://github.com/meshtastic/TAKPacket-SDK#marker--spot-map-b-m-p-s-m
Coordinates are deliberately synthetic, not a deployment location.
"""
import asyncio
from configparser import ConfigParser
import json
import os
import sys
import xml.etree.ElementTree as ET
import pytak

url, uid, label, phase = sys.argv[1:]

class Marker(pytak.QueueWorker):
    async def run(self):
        event = ET.Element('event', version='2.0', uid=uid, type='b-m-p-s-m',
                           time=pytak.cot_time(), start=pytak.cot_time(),
                           stale=pytak.cot_time(3600), how='h-g-i-g-o')
        ET.SubElement(event,'point',lat='1.0',lon='1.0',hae='9999999.0',ce='9999999.0',le='9999999.0')
        detail=ET.SubElement(event,'detail')
        ET.SubElement(detail,'status',readiness='true')
        ET.SubElement(detail,'archive')
        ET.SubElement(detail,'contact',callsign=label)
        ET.SubElement(detail,'color',argb='-65536')
        ET.SubElement(detail,'usericon',iconsetpath='COT_MAPPING_SPOTMAP/b-m-p-s-m/-65536')
        ET.SubElement(detail,'remarks').text='SYNTHETIC PROTOTYPE TEST. Not for navigation. Phase: '+phase
        packet=ET.tostring(event)
        print(json.dumps({'uid':uid,'label':label,'phase':phase,'time':event.get('time'),'stale':event.get('stale'),'type':event.get('type'),'bytes':len(packet)}),flush=True)
        await self.put_queue(packet)
        await asyncio.sleep(5)
        os._exit(0)

async def main():
    parser=ConfigParser()
    parser['sender']={'COT_URL':url}
    config=parser['sender']
    tool=pytak.CLITool(config)
    await tool.setup()
    tool.add_tasks({Marker(tool.tx_queue,config)})
    await tool.run()

asyncio.run(main())
