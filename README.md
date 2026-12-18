# Payback3Patch

Builds a re-signed (and optionally patched) Payback 3 split APK set in GitHub Actions.

Target build (read from the manifest of the `.apks` this repo was set up with):
`net.apex_designs.pb3`, versionCode 20 (v3.0.3). The build aborts on any other package or versionCode.

## 1. Place the original .apks (once)

1. Repo page > **Releases** > **Draft a new release**.
2. Tag: `base-apk` (create new tag on publish). Title: anything.
3. Attach `Payback_3_3_0_3_HQ.apks` (v3.0.3 with the HD textures bundled as `assets/hq_pack.zip`) (drag it in or use the attach box; GitHub allows 2 GB per asset).
4. **Publish release**. Exactly one `.apks` file may be on that release.

The repo is public, so release assets are public too.

## 2. Signing secrets

Repo > Settings > Secrets and variables > Actions. Required: `KEYSTORE_BASE64`,
`KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`. Keep a backup of the keystore: a later
build only installs over an earlier one if it is signed with the same key.

## 3. Build

Actions > **Build patched Payback 3** > **Run workflow**. Download the `Payback3-patched-signed`
artifact (a zip containing `Payback3-patched-signed.apks`) from the run page.

## 4. Install

Uninstall the original Payback 3 first (the signer differs), then install the `.apks` with
Split APKs Installer (SAI), or on a PC: unzip it and run `adb install-multiple *.apk`.

## Patches

`patches/*.patch`, see `patches/README.md`. `scripts/build.sh` is the whole build.


## Auto-build
Every push to `main` builds and signs the patched split set in GitHub Actions (no manual run needed).
Manual run: Actions > Build patched Payback 3 > Run workflow (optional `taa_min_weight`, default 0.7).
Mip bias (sharper textures): `mip_bias` input, default -0.5 (0 = off, -1.0 = sharpest). Patches `libpayback3.so` in the arm64 split, no per-frame cost. Untested on device.
