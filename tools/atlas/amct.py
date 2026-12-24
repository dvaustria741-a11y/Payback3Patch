#!/usr/bin/env python3
"""AMCT texture container (Payback 3 *.amct), read from libpayback3.so v3.0.4 loader 0x17b1bc.

Header, 20 bytes: b'TCMA' (u32 0x414d4354), u32 0, u32 payload_len, u8 format, u8 b13, u8 b14, u8 b15, u16 width, u16 height.
FE.amct: format 3, 2048x2048, payload = LZMA-alone stream (props, u32 dict, u64 size, data) that decodes to
width*height*2 bytes, one little-endian u16 per pixel, row-major, top row first. The pixel is RGBA4444 (NOT luminance + alpha): see rgba4444.py.
The game's streams use lc=5 lp=1 pb=1 which liblzma refuses, so decoding uses tools/atlas/lzd.c (compiled on demand);
encoding uses lc=3 lp=0 pb=2 (the game's decoder takes the props from the stream).
"""
import lzma, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MAGIC = b'TCMA'   # u32 0x414d4354 read little-endian


def _lzd():
    exe = os.path.join(tempfile.gettempdir(), 'p3_lzd')
    src = os.path.join(HERE, 'lzd.c')
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
        cc = shutil.which('cc') or shutil.which('gcc')
        assert cc, 'no C compiler found (needed to read the lc=5 LZMA stream)'
        subprocess.check_call([cc, '-O2', '-o', exe, src])
    return exe


def parse(blob):
    assert blob[:4] == MAGIC and struct.unpack_from('<I', blob, 4)[0] == 0, 'not an AMCT file'
    plen, fmt, b13, b14, b15, w, h = struct.unpack_from('<IBBBBHH', blob, 8)
    assert plen == len(blob) - 20, 'payload length mismatch'
    return dict(fmt=fmt, b13=b13, b14=b14, b15=b15, w=w, h=h, payload=blob[20:])


def decode(blob):
    """-> (header dict, raw bytes of the decoded image)"""
    hd = parse(blob)
    p = hd['payload']
    size = struct.unpack_from('<Q', p, 5)[0]
    with tempfile.TemporaryDirectory() as t:
        a, b = os.path.join(t, 'a.lzma'), os.path.join(t, 'a.bin')
        open(a, 'wb').write(p)
        subprocess.check_call([_lzd(), a, b])
        raw = open(b, 'rb').read()
    assert len(raw) == size
    return hd, raw


def encode(hd, raw):
    f = [{'id': lzma.FILTER_LZMA1, 'dict_size': 1 << 24, 'lc': 3, 'lp': 0, 'pb': 2, 'preset': 9 | lzma.PRESET_EXTREME}]
    body = lzma.compress(raw, format=lzma.FORMAT_RAW, filters=f)
    payload = bytes([(2 * 5 + 0) * 9 + 3]) + struct.pack('<IQ', 1 << 24, len(raw)) + body
    out = MAGIC + struct.pack('<IIBBBBHH', 0, len(payload), hd['fmt'], hd['b13'], hd['b14'], hd['b15'], hd['w'], hd['h']) + payload
    return out


def verify(blob, raw):
    hd, back = decode(blob)
    assert back == raw, 'round trip mismatch (own decoder)'
    p = hd['payload']
    props, dic, size = struct.unpack_from('<BIQ', p, 0)
    assert props == 93
    d = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(p[:5] + struct.pack('<Q', size) + p[13:])
    assert d == raw, 'round trip mismatch (liblzma)'


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'decode':
        hd, raw = decode(open(sys.argv[2], 'rb').read())
        open(sys.argv[3], 'wb').write(raw)
        print('%dx%d format %d, %d bytes' % (hd['w'], hd['h'], hd['fmt'], len(raw)))
    elif len(sys.argv) == 4 and sys.argv[1] == 'png':
        import numpy as np
        from PIL import Image
        hd, raw = decode(open(sys.argv[2], 'rb').read())
        a = np.frombuffer(raw, np.uint8).reshape(hd['h'], hd['w'], 2)
        Image.fromarray(np.dstack([a[..., 0]] * 3 + [a[..., 1]])).save(sys.argv[3])
    else:
        print('usage: amct.py decode <in.amct> <out.bin> | png <in.amct> <out.png>')
