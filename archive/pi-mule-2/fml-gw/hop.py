import glob, sys, time
from meshtastic.serial_interface import SerialInterface
want = int(sys.argv[1])
i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
n = i.localNode; before = n.localConfig.lora.hop_limit
if before != want:
    n.localConfig.lora.hop_limit = want; n.writeConfig("lora"); time.sleep(2)
print("hop_limit", before, "->", want); i.close()
