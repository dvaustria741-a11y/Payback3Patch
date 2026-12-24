#!/usr/bin/env python3
"""UI atlas pixel format of Payback 3 (FE.amct, AMCT format 3, 2048 x 2048), read from the v3.0.5 loader.

The payload is NOT luminance + alpha. Loader 0x17bc2c passes the format number 2 straight to the texture creation
(0x195038) and Vulkan format 2 is R4G4B4A4_UNORM_PACK16 (the RGBA8 path of the same loader passes 0x25 = 37 =
R8G8B8A8_UNORM, the same numbering). The fallback loop at 0x17c894 for GPUs without that format splits every 16-bit word
into four nibbles in the same order. So every pixel is one little-endian u16:

    bits 15..12 R, 11..8 G, 7..4 B, 3..0 A      (straight alpha, no premultiply)

i.e. byte 0 = B<<4 | A, byte 1 = R<<4 | G. The stock icons are white (R=G=B=13..15) with the alpha in the low nibble; their
transparent pixels are R=G=B=0. Glyph_frag_Opt.spv then does rgb = pow(texel.rgb, 2.2), a = texel.a and multiplies both by the
vertex colour (the abgr given to glyph draw 0x24f004).
Writing the same byte into both halves (the old "luminance = alpha" code) puts different values into R, G, B and A, which
is what turned the Scope icon pink: byte 0xE9 -> R=14 G=9 B=14 A=9.
"""
import numpy as np

BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16.0 - 0.5


def pack(rgba, dither=False):
    """uint8 (h, w, 4) RGBA -> uint16 (h, w) words in the atlas layout. Fully transparent pixels become 0 like the stock art."""
    a = np.asarray(rgba, np.uint8)
    h, w = a.shape[:2]
    rgb = a[..., :3].astype(np.float32) / 17.0
    if dither:
        yy, xx = np.mgrid[0:h, 0:w]
        rgb = rgb + BAYER4[yy % 4, xx % 4][..., None]
    q = np.clip(np.rint(rgb), 0, 15).astype(np.uint16)
    al = np.clip(np.rint(a[..., 3].astype(np.float32) / 17.0), 0, 15).astype(np.uint16)
    word = (q[..., 0] << 12) | (q[..., 1] << 8) | (q[..., 2] << 4) | al
    return np.where(al == 0, 0, word).astype(np.uint16)


def pack_mask(alpha, dither=False):
    """uint8 (h, w) alpha -> white icon words (R=G=B=15, A=alpha): the icon is tinted by the draw colour."""
    al = np.asarray(alpha, np.uint8)
    return pack(np.dstack([np.full_like(al, 255)] * 3 + [al]), dither)


def to_bytes(words):
    return np.ascontiguousarray(words, '<u2').tobytes()


def atlas_view(raw):
    """raw 2048*2048*2 atlas bytes -> writable uint16 (2048, 2048) view of the words."""
    return np.frombuffer(bytearray(raw), '<u2').reshape(2048, 2048)


def unpack(words):
    """uint16 words -> uint8 (h, w, 4) RGBA (for previews and tests)."""
    w = np.asarray(words, np.uint16)
    return np.dstack([((w >> s) & 15) * 17 for s in (12, 8, 4, 0)]).astype(np.uint8)
