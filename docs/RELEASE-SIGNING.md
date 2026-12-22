# Release signing

Updates are verified with an ed25519 signature and a SHA256 hash. The public key is in `src/sentinelguard/updates/update_signing.py`. The private key is never stored in the repository.

Signed message: `SentinelGuard-update-v1\n<version tag>\n<installer file name>\n<sha256 hex>`

## Release steps

1. Run `tools\build_release.ps1`. It builds `Setup.exe` and `Setup.exe.sig`, and stops with an error if the private key is missing.
2. Upload **both files** to the GitHub release: `SentinelGuard-vX.Y.Z-Setup.exe` and `SentinelGuard-vX.Y.Z-Setup.exe.sig`. The release tag must be `vX.Y.Z`, the same tag that was signed. Without the `.sig` file the app refuses to install the update.

## Private key

- Path: `%USERPROFILE%\.sentinelguard-signing\update_ed25519.key`
- First-time creation: `python tools\sign_release.py keygen`. It does not overwrite an existing key.
- Keep at least two backups in an encrypted place, such as a password manager or an encrypted USB drive.
- **Changing the key:** publish a transition release that is signed with the old key and contains the new public key.
- **If the key is lost:** installed versions cannot accept new updates, and users have to install a new Setup file by hand.
- **If the key leaks:** the transition release still has to be signed with the leaked key. Until users have moved, their app also accepts updates signed by the attacker. Tell users to install a clean Setup file with the new public key by hand.

## GitHub account

- Two-factor authentication is required, preferably with a passkey or hardware key.
- Give personal access tokens the shortest lifetime and only the repositories and permissions they need. Revoke unused tokens. Never write a token into the repository or a script.
- The signature stops an attacker who takes over the GitHub account from shipping a fake update. This only holds while the private key is kept off GitHub.

## Accepted risk

The app checks the real path of the locked installer file before it runs it. An attacker who can already run code in the same user account could still tamper with folders or junctions. This is outside the threat model.
