import glob, json, sys, time, base64, hashlib
from meshtastic.serial_interface import SerialInterface
from meshtastic.protobuf import channel_pb2
mode = sys.argv[1]
i = SerialInterface(glob.glob("/dev/ttyACM*")[0]); n = i.localNode
state_file = "/home/mule_admin/fml-gw/t1000e-channels-before.json"
if mode == "save-and-swap":
    before = {str(c.index): {"role": int(c.role), "settings": base64.b64encode(c.settings.SerializeToString()).decode()} for c in n.channels if c.role}
    open(state_file, "w").write(json.dumps(before)); import os; os.chmod(state_file, 0o600)
    mt = [c for c in n.channels if c.role and c.settings.name == "MULE-TEST"][0]
    prim = [c for c in n.channels if c.index == 0][0]
    prim.settings.CopyFrom(mt.settings); n.writeChannel(0); time.sleep(2)
    mt.role = channel_pb2.Channel.Role.DISABLED; n.writeChannel(mt.index); time.sleep(2)
elif mode == "restore":
    before = json.loads(open(state_file).read())
    for idx, rec in sorted(before.items(), key=lambda kv: -int(kv[0])):
        c = [c for c in n.channels if c.index == int(idx)][0]
        s = channel_pb2.ChannelSettings(); s.ParseFromString(base64.b64decode(rec["settings"]))
        c.settings.CopyFrom(s); c.role = rec["role"]; n.writeChannel(c.index); time.sleep(2)
time.sleep(3)
i2 = i
for c in n.channels:
    if c.role: print("ch", c.index, "role", int(c.role), "name", repr(c.settings.name), "pskfp", hashlib.sha256(c.settings.psk).hexdigest()[:8])
i.close()
