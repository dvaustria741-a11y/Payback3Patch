#!/usr/bin/env python3
"""Custom player-character animations from the AdarshMPro mod, in base.apk (in place; apksigner re-signs later).

File format (ObjCharacter Anim{Male,Female}.dat; read from libpayback3.so loader 0x346bf8): LZMA-alone stream of
  header : u16 ver(0), u16 clips(59), f32 height-scale, u16 bones(33), u16 parent[32], 3 x (33 x i16[3]) bind data
           (668 bytes, character specific: bone offsets, scale)
  clips  : per clip u16 frames, u16 fps, then (if frames) 33*3*frames delta-coded i16 positions (relative to the
           character's own bind offsets, scaled by its own height) + 33*frames packed quaternions (6 bytes) = 4+396*frames
Male : the mod's file is used as is.
Female: stock female header + stock female clips, with the clips the mod customised (CUSTOM) replaced by the male
        mod's. Same 33-bone hierarchy and bind rotations, so they decode onto the female skeleton.
P3_ANIM=0 disables everything; P3_HELMET_ANIM=0 keeps slot 35 as the plain moving-jump clip (the helmet patch must then run with P3_HELMET_ANIM=0 too); P3_ANIM_FEMALE=0 leaves the female file stock; P3_ANIM_FEMALE_CLIPS="1,2,3,4,6,29" overrides.
P3_JUMP=1 swaps in the custom sprint-pose jump (clip 29); default is the stock jump (it looked like running when standing).
Knife (assets/knife.bin, built by tools/anim/make_attacks.py): clip 50 (held-weapon state 0 = knife) gets 4 attacks of 30 frames on male and female;
scripts/patch_knife.py plays one per attack and leaves the arms stock when idle. P3_KNIFE=0 disables.
"""
import lzma, os, shutil, struct, subprocess, sys, tempfile, zipfile

MALE = 'assets/Data/Additional/ObjCharacterAnimMale.dat'
FEMALE = 'assets/Data/Additional/ObjCharacterAnimFemale.dat'
HDR = 668
CLIPS = 59
JUMP = os.environ.get('P3_JUMP', '0') == '1'   # clip 29 = the game's jump clip; replaced by assets/jump29.bin
CUSTOM = [int(x) for x in os.environ.get('P3_ANIM_FEMALE_CLIPS', '1,2,3,4,6,29' if JUMP else '1,2,3,4,6').split(',') if x.strip()]
RUNJUMP = os.environ.get('P3_RUNJUMP', '1') != '0'
HANIM = os.environ.get('P3_HELMET_ANIM', '1') != '0'   # slot 35 = 9 moving-jump frames + the helmet put-on blocks (tools/anim/make_puton.py, hooked by tools/helmet/helmet.c via scripts/patch_helmet.py)
KNIFE = os.environ.get('P3_KNIFE', '1') != '0'
def _veh_enabled():
    # the longer clip 10 is only valid together with the native hook of patch_vehicle_anim.py (it maps steering to frames 0..15): same conditions here
    if os.environ.get('P3_VEH_ANIM', '1') == '0' or os.environ.get('P3_VCODE', '') != '25' or os.environ.get('P3_RUNTIME', '1') == '0': return False
    try: import keystone  # noqa: F401
    except ImportError: print('patch_anim: keystone-engine missing, vehicle clips not added'); return False
    return True
VEH = _veh_enabled()   # slot 10 (car seat: 16 steering poses) gets the enter/exit clips appended (assets/vehicle/car_seat_ext.bin, tools/anim/make_vehicle.py); scripts/patch_vehicle_anim.py plays them
VEH_SLOT, VEH_STOCK_FRAMES, VEH_FRAMES = 10, 16, 213
KNIFE_FRAMES = {50: 29}   # stock frame counts of the knife slots in v3.0.4; anything else = different build, do not touch
RUN_CLIP = int(os.environ.get('P3_RUN_JUMP_CLIP', '35'))   # slot that holds the GTA V style moving-jump clip (patch_jump.py picks it). NOT 10-28: those are the seated vehicle poses (slot 10 is the car seat, the passenger played the jump when it was overwritten). NOT 56-58: those are the per-weapon-state clips (57 = assault rifle fire layer), overwriting them glitched shooting
HERE = os.path.dirname(os.path.abspath(__file__))

def unpack(raw):
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(raw)

def clips(d):
    ver, n, _, bones = struct.unpack('<HHfH', d[:10])
    assert (ver, n, bones) == (0, CLIPS, 33), (ver, n, bones)
    off, out = HDR, []
    for _ in range(n):
        f, r = struct.unpack('<HH', d[off:off + 4])
        sz = 4 + (396 * f if f else 0)
        out.append((off, sz, f, r)); off += sz
    assert off == len(d), 'clip layout does not add up (%d != %d)' % (off, len(d))
    return out

def pack(like_raw, data):
    props, dic, _ = struct.unpack('<BIQ', like_raw[:13])
    f = [{'id': lzma.FILTER_LZMA1, 'dict_size': dic, 'lc': props % 9, 'lp': (props // 9) % 5,
          'pb': props // 45, 'preset': 9 | lzma.PRESET_EXTREME}]
    new = like_raw[:5] + struct.pack('<Q', len(data)) + lzma.compress(data, format=lzma.FORMAT_RAW, filters=f)
    assert unpack(new) == data
    return new

def main(apk):
    if os.environ.get('P3_ANIM', '1') == '0':
        print('patch_anim: disabled'); return
    mod_raw = open(os.path.join(HERE, '..', 'assets', 'ObjCharacterAnimMale.dat'), 'rb').read()
    with zipfile.ZipFile(apk) as z:
        male_raw, fem_raw = z.read(MALE), z.read(FEMALE)
    mod, sm, sf = unpack(mod_raw), unpack(male_raw), unpack(fem_raw)
    cm, cs, cf = clips(mod), clips(sm), clips(sf)
    assert mod[:HDR] == sm[:HDR], 'mod male skeleton differs from this game build; not applying'
    assert sm[10:74] == sf[10:74] and mod[10:74] == sf[10:74], 'bone hierarchy differs between male and female'
    # move-cycle analysis (clips 4..7) requires every clip to keep its frame count / fps; keep female's own timing there
    for i in range(CLIPS):
        if i in CUSTOM and 4 <= i <= 7:
            assert cm[i][2:] == cf[i][2:], 'clip %d timing differs (would trip the move-cycle check)' % i
    if JUMP:
        jump = open(os.path.join(HERE, '..', 'assets', 'jump29.bin'), 'rb').read()
        o, sz, f, r = cm[29]
        assert len(jump) == 4 + 396 * struct.unpack('<H', jump[:2])[0] and struct.unpack('<HH', jump[:4]) == (f, r), 'jump clip timing differs from stock'
        mod = mod[:o] + jump + mod[o + sz:]
        cm = clips(mod)
        mod_raw = pack(male_raw, mod)
        print('patch_anim: custom jump (clip 29) applied')
    if RUNJUMP and not JUMP:
        HELM = HANIM and RUN_CLIP == 35
        run = open(os.path.join(HERE, '..', 'assets', 'helmet_anim.bin' if HELM else 'jump_run.bin'), 'rb').read()
        assert RUN_CLIP not in range(56, 59) and RUN_CLIP != 29 and not 10 <= RUN_CLIP <= 28, 'slot %d is used by weapon/jump logic' % RUN_CLIP
        o, sz, f, r = cm[RUN_CLIP]
        nf = struct.unpack('<H', run[:2])[0]
        assert len(run) == 4 + 396 * nf, 'run-jump clip is malformed'   # slot may hold a different frame count: the file stores per-clip sizes
        mod = mod[:o] + run + mod[o + sz:]
        cm = clips(mod)
        if RUN_CLIP not in CUSTOM: CUSTOM.append(RUN_CLIP)
        mod_raw = pack(male_raw, mod)
        print('patch_anim: moving-jump clip %swritten to slot %d' % ('(+ helmet put-on frames) ' if HELM else '', RUN_CLIP))
    if KNIFE:
        blob = open(os.path.join(HERE, '..', 'assets', 'knife.bin'), 'rb').read()
        n, p = blob[0], 1
        assert n == len(KNIFE_FRAMES), 'knife.bin has %d clips' % n
        for _ in range(n):
            slot, ln = struct.unpack_from('<BI', blob, p); p += 5
            data = blob[p:p + ln]; p += ln
            nf = struct.unpack('<H', data[:2])[0]
            assert slot in KNIFE_FRAMES and ln == 4 + 396 * nf and nf >= 2, 'knife clip for slot %d is malformed' % slot
            o, sz, f, r = cm[slot]
            assert f == KNIFE_FRAMES[slot] and sm[cs[slot][0]:cs[slot][0] + cs[slot][1]] == mod[o:o + sz], 'knife slot %d is not the stock clip (other game build?)' % slot
            mod = mod[:o] + data + mod[o + sz:]
            cm = clips(mod)
            if slot not in CUSTOM: CUSTOM.append(slot)
        assert p == len(blob)
        mod_raw = pack(male_raw, mod)
        print('patch_anim: knife clips %s written (male + female)' % sorted(KNIFE_FRAMES))
    if VEH:
        ext = open(os.path.join(HERE, '..', 'assets', 'vehicle', 'car_seat_ext.bin'), 'rb').read()
        nf = struct.unpack('<H', ext[:2])[0]
        assert len(ext) == 4 + 396 * nf and nf == VEH_FRAMES, 'car_seat_ext.bin is malformed'
        o, sz, f, r = cm[VEH_SLOT]
        if f == VEH_STOCK_FRAMES and sm[cs[VEH_SLOT][0]:cs[VEH_SLOT][0] + cs[VEH_SLOT][1]] == mod[o:o + sz]:
            mod = mod[:o] + ext + mod[o + sz:]
            cm = clips(mod)
            if VEH_SLOT not in CUSTOM: CUSTOM.append(VEH_SLOT)
            mod_raw = pack(male_raw, mod)
            print('patch_anim: car-seat clip %d extended to %d frames (16 steering + enter/exit clips)' % (VEH_SLOT, nf))
        else:
            print('patch_anim: car-seat clip %d is not the stock clip, vehicle clips not added' % VEH_SLOT)
    new = {MALE: mod_raw}
    if os.environ.get('P3_ANIM_FEMALE', '1') != '0':
        parts = [sf[:HDR]]
        for i in range(CLIPS):
            src, c = (mod, cm[i]) if i in CUSTOM else (sf, cf[i])
            parts.append(src[c[0]:c[0] + c[1]])
        fem = b''.join(parts)
        assert fem[:HDR] == sf[:HDR] and len(clips(fem)) == CLIPS
        new[FEMALE] = pack(fem_raw, fem)
        print('patch_anim: female clips %s from male mod, others stock (%d -> %d bytes)' % (CUSTOM, len(fem_raw), len(new[FEMALE])))
    tmp = tempfile.mkdtemp()
    for ent, data in new.items():
        p = os.path.join(tmp, ent); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(data)
    subprocess.run(['zip', '-q', '-X', '-0', os.path.abspath(apk)] + list(new), cwd=tmp, check=True)
    shutil.rmtree(tmp)
    with zipfile.ZipFile(apk) as z:
        for ent, data in new.items():
            assert z.read(ent) == data and z.getinfo(ent).compress_type == 0
    print('patch_anim: male %d -> %d bytes' % (len(male_raw), len(mod_raw)))

if __name__ == '__main__':
    main(sys.argv[1])
