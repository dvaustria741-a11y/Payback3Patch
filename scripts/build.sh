#!/usr/bin/env bash
# Rebuilds the Payback 3 split set: applies patches/*.patch to the decoded base.apk
# (if any exist), then zipaligns and signs every split with the same key.
# Required env: APKTOOL_JAR, ZIPALIGN, APKSIGNER, AAPT2, KEYSTORE, KS_PASS, KEY_ALIAS, KEY_PASS
set -euo pipefail

# Provenance: read from the uploaded .apks (base.apk manifest), not assumed.
EXPECTED_PACKAGE="net.apex_designs.pb3"
SUPPORTED_VERSION_CODES="24 25"   # 24 = v3.0.5 (full patch set), 25 = v3.0.6 (license patch only, see SKIP_LIB_PATCHES)

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$ROOT/work"
OUT="$ROOT/out"
IN_APKS="${1:?usage: scripts/build.sh <input.apks>}"

for v in APKTOOL_JAR ZIPALIGN APKSIGNER AAPT2 KEYSTORE KS_PASS KEY_ALIAS KEY_PASS; do
  [ -n "${!v:-}" ] || { echo "::error::missing env $v"; exit 1; }
done
[ -f "$KEYSTORE" ] || { echo "::error::keystore not found: $KEYSTORE"; exit 1; }

rm -rf "$WORK" "$OUT"
mkdir -p "$WORK/in" "$WORK/stage" "$WORK/signed" "$OUT"
unzip -q "$IN_APKS" -d "$WORK/in"
[ -f "$WORK/in/base.apk" ] || { echo "::error::no base.apk inside $IN_APKS"; ls "$WORK/in"; exit 1; }

# Validate input identity before touching anything.
pkg="$("$AAPT2" dump packagename "$WORK/in/base.apk")"
vcode="$("$AAPT2" dump badging "$WORK/in/base.apk" | sed -n "s/^package: .*versionCode='\([0-9]*\)'.*/\1/p")"
echo "input: package=$pkg versionCode=$vcode"
[ "$pkg" = "$EXPECTED_PACKAGE" ] || { echo "::error::package $pkg != $EXPECTED_PACKAGE"; exit 1; }
case " $SUPPORTED_VERSION_CODES " in *" $vcode "*) ;; *) echo "::error::versionCode $vcode not in ($SUPPORTED_VERSION_CODES) (patches target the builds in this repo's README)"; exit 1;; esac

# v3.0.6 (versionCode 25): libpayback3.so and Shaders.pack changed, so every patch below that carries code offsets or shader contents only
# knows v3.0.5. Until they are ported, 3.0.6 gets only the smali license patch (patches/*.patch), the dex compression and the signing.
SKIP_LIB_PATCHES=0; [ "$vcode" = "25" ] && SKIP_LIB_PATCHES=1
py() { if [ "$SKIP_LIB_PATCHES" = "1" ]; then echo "skip $(basename "$1") (v3.0.6 is not supported by this patch yet)"; else python3 "$@"; fi; }

# patch_fps.py and patch_menu.py carry per-version site tables (v3.0.3 = 20, v3.0.4 = 22) and abort on any other lib.

cp "$WORK"/in/*.apk "$WORK/stage/"

shopt -s nullglob
patch_files=("$ROOT"/patches/*.patch)
[ "${P3_SMALI:-1}" = "0" ] && patch_files=()   # crash hunting: no apktool round trip, no license patch (re-sign only)
if [ "${#patch_files[@]}" -eq 0 ]; then
  echo "no patches/*.patch found: repackage and re-sign only"
else
  java -jar "$APKTOOL_JAR" d -f -o "$WORK/decoded" "$WORK/in/base.apk"
  for p in "${patch_files[@]}"; do
    echo "applying $(basename "$p")"
    (cd "$WORK/decoded" && patch -p1 --no-backup-if-mismatch < "$p")
  done
  java -jar "$APKTOOL_JAR" b -o "$WORK/stage/base.apk" "$WORK/decoded"
fi

# Shader patch (sharper final image). Edits Shaders.pack inside base.apk; apksigner re-signs below.
py "$ROOT/scripts/patch_shaders.py" "$WORK/stage/base.apk"

# Own Shoot button glyph in the UI atlas (FE.amct), same size as the stock glyph. P3_GLYPHS=0 disables.
py "$ROOT/scripts/patch_glyphs.py" "$WORK/stage/base.apk"
# Minimap frame: glyph 1 (the ring) redrawn as the rounded rectangle of patch_minimap.py. P3_MINIMAP=0 disables.
py "$ROOT/scripts/patch_minimap_ring.py" "$WORK/stage/base.apk"

# Custom male player-character animations (from the AdarshMPro mod). P3_ANIM=0 disables.
py "$ROOT/scripts/patch_anim.py" "$WORK/stage/base.apk"

# Native patch (sharper textures): global negative mip LOD bias in the arm64 split. P3_MIP_BIAS=0 disables.
if [ "${P3_RUNTIME:-1}" = "0" ]; then py "$ROOT/scripts/patch_native.py" "$WORK/stage/split_config.arm64_v8a.apk"; fi

# FPS patch: adds a 120 option to Target FPS (only offered on ~120 Hz displays). P3_FPS120=0 disables.
py "$ROOT/scripts/patch_fps.py" "$WORK/stage/split_config.arm64_v8a.apk"

# NATIVE RES (experimental): scene targets at full resolution instead of the game's 0.5 TAA scale. Off unless P3_NATIVE_RES=1.
py "$ROOT/scripts/patch_native_res.py" "$WORK/stage/split_config.arm64_v8a.apk"

# INDIRECT FULL (experimental): path tracing / indirect light targets at scene resolution instead of 0.5 of it. Off unless P3_INDIRECT_FULL=1.
py "$ROOT/scripts/patch_indirect_full.py" "$WORK/stage/split_config.arm64_v8a.apk"

# NO JITTER, always-on build-time variant (old workflow input, removed): camera jitter amplitude forced to 0. Off unless P3_NO_JITTER=1.
# By default NO JITTER is linked to the in-game REMOVE GRAIN row instead (patch_menu.py jitter hook + patch_shaders.py TAA blend, P3_JITTER_LINK=0 disables).
py "$ROOT/scripts/patch_no_jitter.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Adjustable rows in Options > Graphics (MIP BIAS / TAA FLOOR / INDIRECT BLEND). P3_RUNTIME=0 disables
# (then the old workflow inputs bake the values in at build time).
py "$ROOT/scripts/patch_menu.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Radio song picker core (v3.0.4 only; appends to the patch_menu cave, so it must run after patch_menu.py). P3_RADIO=0 disables.
# Play a song: write its 4-digit number (see tools/radio/README.md) into P3Radio.txt next to P3Patch.ini.
py "$ROOT/scripts/patch_radio.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Camera button in the vehicle HUD, next to the stock Radio button (toggles IN VEHICLE camera First/Third person; appends to the patch_menu cave, so it must run after patch_menu.py). P3_CAMERA_BTN=0 disables.
py "$ROOT/scripts/patch_camera_btn.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Own HUD images from assets/hud/hud.json (docs/CUSTOM_HUD.md). Must run after patch_camera_btn.py. P3_HUD_IMAGES=0 disables.
py "$ROOT/scripts/patch_hud_images.py" "$WORK/stage/base.apk" "$WORK/stage/split_config.arm64_v8a.apk"

# In-game radio panel v2 (opened by the stock radio button; drawn from the vehicle HUD with sprites from assets/radio_v2 + the game's text function). Its sprites go into the UI atlas
# below the HUD images, so it runs after patch_hud_images.py (and after patch_menu.py: appends to the cave). P3_RADIO_UI=0 disables.
py "$ROOT/scripts/patch_radio_ui.py" "$WORK/stage/base.apk" "$WORK/stage/split_config.arm64_v8a.apk"

# Play the jump clip while walking/running too (the game only plays it when standing still). Its code goes in the patch_menu cave, so it runs after patch_menu.py. P3_RUNJUMP=0 disables.
py "$ROOT/scripts/patch_jump.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Knife: stock arms when idle, a different attack each time (clip 50, written by patch_anim.py). Appends to the patch_menu cave, so it runs after
# patch_menu.py and before patch_licm.py. P3_KNIFE=0 disables.
py "$ROOT/scripts/patch_knife.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Minimap in the GTA 6 style (rounded rectangle, N badge in the corner; tools/minimap/minimap.c, docs/CUSTOM_HUD.md). Appends to the patch_menu cave, so it runs after patch_menu.py
# and before patch_licm.py. P3_MINIMAP=0 disables.
py "$ROOT/scripts/patch_minimap.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Helmet shop step 1: one extra shop spot (copy of shop 0, moved a few metres) added to the loc lists just before SHOP_Init (tools/helmet_shop/helmet_shop.c). Appends to the patch_menu cave,
# so it runs after patch_menu.py and before patch_licm.py. P3_HELMET_SHOP=0 disables.
py "$ROOT/scripts/patch_helmet_shop.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Helmet core: HELMET button in the vehicle HUD, damage cut, probe line (tools/helmet/helmet.c). Chains onto the radio_ui hook sites, so it runs after patch_radio_ui.py
# and after patch_menu.py (appends to the cave), before patch_licm.py. P3_HELMET=0 disables.
py "$ROOT/scripts/patch_helmet.py" "$WORK/stage/split_config.arm64_v8a.apk"


# FPS BOOST data (v3.0.4 only): replacement shader modules (fewer cloud march steps + loop-invariant hoisting) appended to the end of the patch_menu cave, so it
# must run last of the lib patches and after patch_shaders.py (it reads the final Shaders.pack). Needs spirv-tools. P3_LICM=0 disables (also removes the row).
py "$ROOT/scripts/patch_licm.py" "$WORK/stage/base.apk" "$WORK/stage/split_config.arm64_v8a.apk"
py "$ROOT/scripts/patch_fogskip.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Smaller install: deflate classes*.dex (stock stores them uncompressed, 17 MB -> ~7 MB). P3_COMPRESS_DEX=0 disables.
if [ "${P3_COMPRESS_DEX:-1}" != "0" ]; then python3 "$ROOT/scripts/compress_dex.py" "$WORK/stage/base.apk" "$WORK/stage/split_gpdeku.apk"; fi

# 16 KB page alignment needs build-tools 35+; fall back to 4 KB page alignment.
if "$ZIPALIGN" 2>&1 | grep -q -- '-P'; then ZA_FLAGS=(-P 16 -f); else ZA_FLAGS=(-p -f); fi
echo "zipalign flags: ${ZA_FLAGS[*]}"

for f in "$WORK"/stage/*.apk; do
  n="$(basename "$f")"
  "$ZIPALIGN" "${ZA_FLAGS[@]}" 4 "$f" "$WORK/signed/$n"
  KS_PASS="$KS_PASS" KEY_PASS="$KEY_PASS" "$APKSIGNER" sign \
    --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" \
    --ks-pass env:KS_PASS --key-pass env:KEY_PASS \
    --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
    "$WORK/signed/$n"
done

# Every split must carry the same signer or the install is rejected.
certs="$(for f in "$WORK"/signed/*.apk; do "$APKSIGNER" verify --print-certs "$f" | sed -n 's/.*certificate SHA-256 digest: //p' | head -1; done | sort -u)"
[ "$(printf '%s\n' "$certs" | wc -l)" -eq 1 ] || { echo "::error::splits have different signers"; exit 1; }
echo "signer SHA-256: $certs"

# Flat zip, same layout as the input .apks (installable by Split APKs Installer / adb install-multiple).
(cd "$WORK/signed" && zip -0 -X -q "$OUT/Payback3-patched-signed.apks" ./*.apk)
ls -la "$OUT"
