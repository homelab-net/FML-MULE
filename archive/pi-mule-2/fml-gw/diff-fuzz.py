#!/usr/bin/env python3
"""Differential fuzz: reference C Unishox2 (via the binding) vs unishox2_decode.

Bench only. The C side runs in a child process under RLIMIT_AS and is given a
64 MiB output buffer for inputs of at most 48 bytes. Each repeat code expands
to at most ~133k bytes and 48 bytes hold at most ~20 such codes, so the buffer
cannot be overrun.
"""
import json
import random
import resource
import subprocess
import sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
SEED = 20261023
CHILD = r"""
import json, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
import unishox2
for line in sys.stdin:
    data = bytes.fromhex(line.strip())
    try:
        r = {"ok": unishox2.decompress(data, 64 << 20)}
    except UnicodeDecodeError:
        r = {"err": "utf8"}
    except Exception as e:
        r = {"err": type(e).__name__}
    print(json.dumps(r), flush=True)
"""


def main() -> None:
    sys.path.insert(0, ".")
    import unishox2_decode as u

    rng = random.Random(SEED)
    inputs = [bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 48))) for _ in range(N)]
    child = subprocess.run([sys.argv[2] if len(sys.argv) > 2 else sys.executable, "-I", "-c", CHILD],
                           input="\n".join(b.hex() for b in inputs) + "\n",
                           capture_output=True, text=True, timeout=3600)
    results = [json.loads(x) for x in child.stdout.splitlines()]
    if len(results) != len(inputs):
        print(json.dumps({"fatal": "child died", "got": len(results), "rc": child.returncode,
                          "stderr": child.stderr[-300:]}))
        return
    stats = {"n": N, "agree_ok": 0, "agree_err": 0, "py_overlap_refused": 0,
             "c_ok_py_err": 0, "c_err_py_ok": 0, "differ": 0}
    examples = []
    for data, c in zip(inputs, results):
        try:
            p = {"ok": u.decode(data, 64 << 20)}
        except u.Unishox2Error as e:
            p = {"err": str(e)}
        if "ok" in c and "ok" in p:
            if c["ok"] == p["ok"]:
                stats["agree_ok"] += 1
            else:
                stats["differ"] += 1
                examples.append({"in": data.hex(), "c": c["ok"][:40], "py": p["ok"][:40]})
        elif "err" in c and "err" in p:
            stats["agree_err"] += 1
        elif "err" in p and p["err"] == "overlapping repeat":
            stats["py_overlap_refused"] += 1
        elif "ok" in c:
            stats["c_ok_py_err"] += 1
            examples.append({"in": data.hex(), "c": c["ok"][:40], "py_err": p["err"]})
        else:
            stats["c_err_py_ok"] += 1
            examples.append({"in": data.hex(), "c_err": c["err"], "py": p["ok"][:40]})
    print(json.dumps(stats))
    for e in examples[:10]:
        print(json.dumps(e, ensure_ascii=False))


main()
