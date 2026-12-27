---
name: new-version
description: Release a new Sentinel Guard version. Use when the maintainer asks to prepare, build or publish a release.
---

# Release a version

Publishing needs the maintainer's explicit yes each time. Preparing does not.

1. Run `gh release list` and `git tag`. Never reuse a number, not even one whose release was deleted (v0.1.8).
2. On a release branch, set the version in `src/sentinelguard/updates/version_manager.py` and the default `MyAppVersion` in `installer/SentinelGuard.iss` and `installer/UsbShield.iss`. Update the `whats_new.*` texts in `assets/locales` (en, de, tr).
3. Run the Python and Pester tests. Have a reviewer who did not write the change read the diff.
4. Open a pull request, wait for green CI and for the maintainer to approve the merge.
5. Build from the merged commit: `powershell -File tools\build_release.ps1`. It stops if the signing key is missing. Never create a new key to get past that, see `docs/RELEASE-SIGNING.md`.
6. Install the Setup file, start the app and update from the previous version. Without this step the broken v0.1.8 updater was released.
7. Ask the maintainer. After the yes, push the tag and upload exactly two files: `SentinelGuard-vX.Y.Z-Setup.exe` and its `.sig`. Older files stay in `release\`, do not upload them.
8. Release notes are in English and contain the SHA256. Compare it with the digest GitHub shows.
