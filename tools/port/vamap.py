#!/usr/bin/env python3
"""Virtual-address map between two libpayback3.so builds (old -> new).

code/rodata (PT_LOAD #1): instruction alignment from align.py.
.data.rel.ro (PT_LOAD #2) and .data (file part of PT_LOAD #3): 8-byte units with pointer-looking values masked, aligned the same way.
.bss and anything else: from ADRP+ADD/LDR/STR pairs found at aligned instructions (old target -> new target).
Usage: vamap.py old.so new.so 0xADDR [0xADDR ...]
"""
import bisect, difflib, struct, sys
import numpy as np
sys.path.insert(0, __import__('os').path.dirname(__file__))
import align as A


class VaMap:
    def __init__(self, old, new):
        r = A.align(old, new)
        self.r = r
        self.do, self.dn = r['do'], r['dn']
        self.so, self.sn = r['so'], r['sn']
        self.mapping, self.exact = r['mapping'], r['exact']
        self.wo, self.wn = r['wo'], r['wn']
        self._data()
        self._xrefs()

    # ---- helpers
    @staticmethod
    def _seg(segs, va):
        for off, v, fs, ms, fl in segs:
            if v <= va < v + ms: return off, v, fs, ms
        return None

    def _u64(self, d, segs, k):
        off, v, fs, ms, fl = segs[k]
        n = fs // 8
        return np.frombuffer(d[off:off + n * 8], dtype='<u8')

    def _data(self):
        """align segment 2 (and the file part of segment 3) as u64 units; pointer-like values masked"""
        self.dmaps = []
        for k in (1, 2):                                  # indices into segs: 0=code, 1=data.rel.ro, 2=data (+bss)
            uo, un = self._u64(self.do, self.so, k), self._u64(self.dn, self.sn, k)
            def mask(u):
                m = u.copy()
                p = (u >= np.uint64(0x1000)) & (u < np.uint64(0x8000000))
                m[p] = np.uint64(0xFFFFFFFFFFFF0000)
                return m
            mo, mn_ = mask(uo), mask(un)
            sm = difflib.SequenceMatcher(None, mo.tolist(), mn_.tolist(), autojunk=False)
            mp = np.full(len(uo), -1, dtype=np.int64)
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == 'equal': mp[i1:i2] = np.arange(j1, j2)
            self.dmaps.append((self.so[k][1], self.sn[k][1], mp))

    def _xrefs(self):
        """adrp+add/ldr/str pairs at aligned code: old target -> new target"""
        wo, wn, m = self.wo, self.wn, self.mapping
        self.x = {}
        idx = np.nonzero((wo & np.uint32(0x9F000000)) == np.uint32(0x90000000))[0]
        def adrp_target(w, pc):
            immlo = (w >> 29) & 3; immhi = (w >> 5) & 0x7FFFF
            imm = (immhi << 2) | immlo
            if imm & (1 << 20): imm -= 1 << 21
            return (pc & ~0xFFF) + (imm << 12)
        vo, vn = self.r['vo'], self.r['vn']
        for i in idx:
            j = m[i]
            if j < 0: continue
            wa, wb = int(wo[i]), int(wn[j])
            rd = wa & 0x1F
            for k in range(1, 5):
                if i + k >= len(wo) or m[i + k] != j + k: break
                x, y = int(wo[i + k]), int(wn[j + k])
                rn = (x >> 5) & 0x1F
                if rn != rd: continue
                if (x & 0x7F800000) == 0x11000000: sh = 0; imm = (x >> 10) & 0xFFF; imm <<= 12 if (x >> 22) & 1 else 0
                elif (x & 0x3B000000) == 0x39000000:
                    size = (x >> 30) & 3; opc_v = (x >> 26) & 1; opc = (x >> 22) & 3
                    scale = size if not opc_v else (size if opc_v and size else 0)
                    if opc_v and (opc & 2): scale = 4
                    imm = ((x >> 10) & 0xFFF) << scale
                else: continue
                ra = adrp_target(wa, vo + i * 4) + imm
                rb = adrp_target(wb, vn + j * 4) + (((y >> 10) & 0xFFF) << (12 if (y >> 22) & 1 else 0) if (y & 0x7F800000) == 0x11000000 else 0)
                # recompute rb imm with the same decoding as ra
                if (y & 0x7F800000) == 0x11000000: immb = ((y >> 10) & 0xFFF) << (12 if (y >> 22) & 1 else 0)
                else:
                    size = (y >> 30) & 3; opc_v = (y >> 26) & 1; opc = (y >> 22) & 3
                    scale = size if not opc_v else (size if opc_v and size else 0)
                    if opc_v and (opc & 2): scale = 4
                    immb = ((y >> 10) & 0xFFF) << scale
                rb = adrp_target(wb, vn + j * 4) + immb
                self.x.setdefault(ra, {}).setdefault(rb, 0)
                self.x[ra][rb] += 1
        self.xmap = {a: max(c.items(), key=lambda kv: kv[1])[0] for a, c in self.x.items()}
        self.xkeys = sorted(self.xmap)

    # ---- public
    def map(self, va, kind=None):
        """returns (new_va, how) or (None, why)"""
        vo = self.r['vo']
        c0 = self.so[0]
        if c0[1] <= va < c0[1] + c0[2]:
            i = va // 4
            j = self.mapping[i]
            if j < 0: return None, 'code changed'
            return self.r['vn'] + int(j) * 4 + (va & 3), 'code' if self.exact[i] else 'code?'
        for (vo_, vn_, mp) in self.dmaps:
            if vo_ <= va < vo_ + len(mp) * 8:
                u = (va - vo_) // 8
                j = mp[u]
                if j >= 0: return vn_ + int(j) * 8 + ((va - vo_) & 7), 'data'
        if va in self.xmap: return self.xmap[va], 'xref'
        # nearest xref below with the same delta as the next one above
        k = bisect.bisect_right(self.xkeys, va)
        if 0 < k < len(self.xkeys):
            lo, hi = self.xkeys[k - 1], self.xkeys[k]
            dl, dh = self.xmap[lo] - lo, self.xmap[hi] - hi
            if dl == dh and hi - lo < 0x4000: return va + dl, 'xref-delta'
        return None, 'unknown'


if __name__ == '__main__':
    vm = VaMap(sys.argv[1], sys.argv[2])
    for a in sys.argv[3:]:
        va = int(a, 16)
        n, how = vm.map(va)
        print('%#x -> %s (%s)' % (va, hex(n) if n else None, how))
