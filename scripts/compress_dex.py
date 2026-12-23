#!/usr/bin/env python3
"""Deflate classes*.dex inside the given APK(s) (stock stores them uncompressed).
Every other entry is copied byte-for-byte with its original method, so the
alignment pass that follows still sees the stored libs/assets it expects.
Usage: compress_dex.py <apk> [<apk> ...]"""
import os, re, sys, zipfile

def run(path):
    tmp = path + ".tmp"
    saved = 0
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if re.fullmatch(r"classes\d*\.dex", info.filename) and info.compress_type == zipfile.ZIP_STORED:
                ni = zipfile.ZipInfo(info.filename, info.date_time)
                ni.external_attr = info.external_attr
                zout.writestr(ni, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            else:
                zout.writestr(info, data, compress_type=info.compress_type)
    before, after = os.path.getsize(path), os.path.getsize(tmp)
    os.replace(tmp, path)
    print(f"compress_dex: {os.path.basename(path)} {before/1e6:.1f} -> {after/1e6:.1f} MB")

for p in sys.argv[1:]:
    run(p)
