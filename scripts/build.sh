#!/usr/bin/env bash
# Rebuilds the Payback 3 split set: applies patches/*.patch to the decoded base.apk
# (if any exist), then zipaligns and signs every split with the same key.
# Required env: APKTOOL_JAR, ZIPALIGN, APKSIGNER, AAPT2, KEYSTORE, KS_PASS, KEY_ALIAS, KEY_PASS
set -euo pipefail

# Provenance: read from the uploaded .apks (base.apk manifest), not assumed.
EXPECTED_PACKAGE="net.apex_designs.pb3"
SUPPORTED_VERSION_CODES="24 25"   # 24 = v3.0.5, 25 = v3.0.6 (both with the full patch set; see PORTED_306)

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
export P3_VCODE="$vcode"   # scripts/p3ver.py: 25 = v3.0.6 (addresses / guards / blobs are mapped), anything else = v3.0.5 as before
[ "$pkg" = "$EXPECTED_PACKAGE" ] || { echo "::error::package $pkg != $EXPECTED_PACKAGE"; exit 1; }
case " $SUPPORTED_VERSION_CODES " in *" $vcode "*) ;; *) echo "::error::versionCode $vcode not in ($SUPPORTED_VERSION_CODES) (patches target the builds in this repo's README)"; exit 1;; esac

# v3.0.6 (versionCode 25): libpayback3.so and Shaders.pack changed, so every patch that carries code offsets or shader contents has a v3.0.6 table (scripts/p3ver.py, tools/port).
# A script missing from PORTED_306 below is skipped on 3.0.6 (none are at the moment); on 3.0.5 everything runs as before.
SKIP_LIB_PATCHES=0; [ "$vcode" = "25" ] && SKIP_LIB_PATCHES=1
# Scripts already ported to v3.0.6 (their 3.0.6 tables pass every guard on the real 3.0.6 libpayback3.so). Add a script here when it is ported.
PORTED_306=" patch_fps.py patch_menu.py patch_radio.py patch_camera_btn.py patch_hud_images.py patch_radio_ui.py patch_jump.py patch_knife.py patch_vehicle_anim.py patch_minimap.py patch_helmet_shop.py patch_helmet.py patch_layout.py patch_trace.py patch_glyphs.py patch_minimap_ring.py patch_anim.py patch_shaders.py patch_licm.py patch_fogskip.py patch_native_res.py patch_indirect_full.py patch_no_jitter.py "
py() { if [ "$SKIP_LIB_PATCHES" = "1" ] && [ "${PORTED_306#* $(basename "$1") }" = "$PORTED_306" ]; then echo "skip $(basename "$1") (v3.0.6 is not supported by this patch yet)"; else python3 "$@"; fi; }

# patch_fps.py and patch_menu.py carry per-version site tables (v3.0.3 = 20, v3.0.4 = 22) and abort on any other lib.

cp "$WORK"/in/*.apk "$WORK/stage/"

# Crash log (tools/p3log/P3Log.java): compiled with javac + d8 from the runner's Android SDK and injected as an extra classes<N>.dex, hooked in at the start of
# Application.attachBaseContext. Writes Download/Payback3_log_<time>.txt (+ Payback3_trace_*.bin for native crash / ANR traces) on the phone. P3_LOG=0 disables.
# A failure here only skips the logger, it never fails the build.
LOG_DEX=""
if [ "${P3_LOG:-1}" != "0" ] && [ "${P3_SMALI:-1}" != "0" ]; then
  SDK_DIR="$(cd "$(dirname "$APKSIGNER")/../.." && pwd)"
  AJAR="$(ls -d "$SDK_DIR"/platforms/android-*/android.jar 2>/dev/null | sort -V | tail -1 || true)"
  D8BIN="$(dirname "$APKSIGNER")/d8"
  if [ -n "$AJAR" ] && [ -x "$D8BIN" ] && command -v javac >/dev/null; then
    rm -rf "$WORK/p3log" && mkdir -p "$WORK/p3log/cls" "$WORK/p3log/dex"
    if javac --release 8 -Xlint:-options -cp "$AJAR" -d "$WORK/p3log/cls" "$ROOT/tools/p3log/net/apex_designs/pb3/P3Log.java" \
       && "$D8BIN" --release --min-api 24 --lib "$AJAR" --output "$WORK/p3log/dex" $(find "$WORK/p3log/cls" -name '*.class'); then
      LOG_DEX="$WORK/p3log/dex/classes.dex"; echo "p3log: compiled ($(stat -c %s "$LOG_DEX") bytes)"
    else echo "::warning::p3log: compile/d8 failed, building without the crash logger"; fi
  else echo "::warning::p3log: android.jar ($AJAR), d8 ($D8BIN) or javac missing, building without the crash logger"; fi
fi
LOG_HOOKED=0

shopt -s nullglob
patch_files=("$ROOT"/patches/*.patch)
[ "${P3_SMALI:-1}" = "0" ] && patch_files=()   # crash hunting: no apktool round trip, no license patch (re-sign only)
if [ "${#patch_files[@]}" -eq 0 ]; then
  echo "no patches/*.patch found: repackage and re-sign only"
else
  # -r: do NOT decode/rebuild resources. apktool turns res references it cannot resolve into @null (the pob_mute_button_icon_selector_default selector lost both drawables -> InflateException when the PubMatic video ad shows). Only smali is patched, so resources.arsc / AndroidManifest.xml / res/ stay byte-identical.
  java -jar "$APKTOOL_JAR" d -r -f -o "$WORK/decoded" "$WORK/in/base.apk"
  for p in "${patch_files[@]}"; do
    echo "applying $(basename "$p")"
    (cd "$WORK/decoded" && patch -p1 --no-backup-if-mismatch < "$p")
  done
  if [ -n "$LOG_DEX" ]; then
    APPSMALI="$(find "$WORK/decoded" -path '*/smali*/com/pairip/application/Application.smali' | head -1)"
    HOOKLINE='invoke-static {p1}, Lcom/pairip/licensecheck/LicenseClient;->checkLicense(Landroid/content/Context;)V'
    if [ -n "$APPSMALI" ] && grep -qF "$HOOKLINE" "$APPSMALI"; then
      sed -i "0,/$(printf '%s' "$HOOKLINE" | sed 's/[][\\.*^$/]/\\&/g')/s//invoke-static {p1}, Lnet\/apex_designs\/pb3\/P3Log;->start(Landroid\/content\/Context;)V\n\n    &/" "$APPSMALI"
      grep -n "P3Log" "$APPSMALI" && LOG_HOOKED=1
    else echo "::warning::p3log: Application.attachBaseContext hook site not found, building without the crash logger"; fi
  fi
  java -jar "$APKTOOL_JAR" b -o "$WORK/stage/base.apk" "$WORK/decoded"
  if [ "$LOG_HOOKED" = "1" ]; then
    python3 - "$WORK/stage/base.apk" "$LOG_DEX" <<'PYEOF'
import re, sys, zipfile
apk, dex = sys.argv[1:3]
with zipfile.ZipFile(apk, "a") as z:
    n = len([x for x in z.namelist() if re.fullmatch(r"classes\d*\.dex", x)]) + 1
    z.write(dex, f"classes{n}.dex", compress_type=zipfile.ZIP_STORED)
    print(f"p3log: added classes{n}.dex")
PYEOF
  fi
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

# Car enter animation (v3.0.6): get-in clips appended to the car-seat clip (patch_anim.py) played by a hook in the anim builder + one in the enter-vehicle handler
# (docs/VEHICLE_ANIM.md). Appends to the patch_menu cave, so it runs after patch_menu.py and before patch_licm.py. P3_VEH_ANIM=0 disables.
py "$ROOT/scripts/patch_vehicle_anim.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Minimap in the GTA 6 style (rounded rectangle, N badge in the corner; tools/minimap/minimap.c, docs/CUSTOM_HUD.md). Appends to the patch_menu cave, so it runs after patch_menu.py
# and before patch_licm.py. P3_MINIMAP=0 disables.
py "$ROOT/scripts/patch_minimap.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Helmet shop step 1: one extra shop spot (copy of shop 0, moved a few metres) added to the loc lists just before SHOP_Init (tools/helmet_shop/helmet_shop.c). Appends to the patch_menu cave,
# so it runs after patch_menu.py and before patch_licm.py. P3_HELMET_SHOP=0 disables.
py "$ROOT/scripts/patch_helmet_shop.py" "$WORK/stage/split_config.arm64_v8a.apk"

# Helmet core: HELMET button in the vehicle HUD, damage cut, probe line (tools/helmet/helmet.c). Chains onto the radio_ui hook sites, so it runs after patch_radio_ui.py
# and after patch_menu.py (appends to the cave), before patch_licm.py. P3_HELMET=0 disables.
py "$ROOT/scripts/patch_helmet.py" "$WORK/stage/split_config.arm64_v8a.apk"
# HUD draw trace (diagnostic, off unless P3_TRACE=1 = workflow input hud_trace): entry hooks on the HUD draw functions + an on-screen table of the call sites, to find the code that draws the stars / ammo / money. After patch_menu.py (cave).
# On-foot HUD layout (stars top-right, weapon / ammo / money cluster down): entry hooks on the text / glyph draw functions that offset the stock call sites (tools/layout/layout.c). After patch_menu.py (cave). P3_LAYOUT=0 disables (and use that with P3_TRACE=1: same hooks).
py "$ROOT/scripts/patch_layout.py" "$WORK/stage/split_config.arm64_v8a.apk"
py "$ROOT/scripts/patch_trace.py" "$WORK/stage/split_config.arm64_v8a.apk"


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
