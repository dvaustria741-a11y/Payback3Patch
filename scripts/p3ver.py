"""Version helper for the patch scripts. build.sh exports P3_VCODE (versionCode of the input base.apk): 24 = v3.0.5, 25 = v3.0.6.
A(x): an address of the v3.0.5 libpayback3.so -> the same address in v3.0.6 when P3_VCODE=25 (table tools/port/sites306.json, made with tools/port/vamap.py;
code and .data are exact matches of the aligned libs, .bss is +0xe00, patch_menu's own bss words are BSS+off with BSS 0x537de58 -> 0x537ec58). Unknown values are returned unchanged.
F(name): asset file name -> its 3.0.6 build (assets/<name>_306.*, made by tools/port/build306.py) when P3_VCODE=25."""
import json, os
V306 = os.environ.get('P3_VCODE', '') == '25'
_T = {}
if V306:
    _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'port', 'sites306.json')
    _T = {int(k, 16): int(v, 16) for k, v in json.load(open(_p)).items()}
_BLOBS = ('camera_btn', 'helmet', 'helmet_shop', 'hud_images', 'minimap', 'radio_ui', 'trace', 'layout')


def A(x):
    return _T.get(x, x) if V306 else x


def F(name):
    base, ext = os.path.splitext(name)
    return base + '_306' + ext if V306 and base in _BLOBS else name


def G(name, guards):
    """GUARDS of a script: on v3.0.6 the PC-relative words (bl / b / adrp) differ, so the expected words come from tools/port/guards306.json (made by tools/port/genguards.py:
    the 3.0.5 guard must equal the stock 3.0.5 word, the 3.0.6 word at the mapped address must be the same instruction, and its bl/b target must be the mapped target)."""
    if not V306:
        return guards
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'port', 'guards306.json')
    new = {int(k, 16): v for k, v in json.load(open(p))[name].items()}
    assert set(new) == set(guards), 'guard sites of %s do not match tools/port/guards306.json' % name
    return new
