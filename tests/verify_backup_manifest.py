# -*- coding: utf-8 -*-
"""校验备份 MANIFEST（相对路径、大小、SHA256）。"""
import hashlib
import os
import sys

dst = sys.argv[1]
manifest = os.path.join(dst, "MANIFEST.sha256")
bad = 0
n = 0
with open(manifest, "r", encoding="utf-8-sig") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        h, size, rel = line.split("  ", 2)
        path = os.path.join(dst, rel.replace("/", os.sep))
        n += 1
        if not os.path.exists(path):
            print("MISSING", rel)
            bad += 1
            continue
        if os.path.getsize(path) != int(size):
            print("SIZE", rel)
            bad += 1
        real = hashlib.sha256(open(path, "rb").read()).hexdigest().upper()
        if real != h:
            print("HASH", rel)
            bad += 1
print("CHECKED=%d BAD=%d" % (n, bad))
