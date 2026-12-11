# SentinelGuard Threat Model

Status: describes `main` as of 2026-12-11. Items marked **pending in branch X** are implemented on a branch that is not merged yet and are not part of any release. Items marked **untested** have not been verified on real hardware.

## 1. Scope and goal

SentinelGuard is a deterrent, not a prevention tool. It aims to make taking an unattended laptop noisy and conspicuous in places such as libraries and cafés. It does not stop anyone from taking, opening, wiping, or using the device.

"Protected" means only this: the app is running, protection is armed, at least one sensor (USB, power adapter, keyboard/mouse input, camera) is still working, and an event from a working sensor starts a siren until the correct PIN is entered. It does not mean the device is locked, the data is encrypted, or the alarm is guaranteed to sound. The siren runs in the same user-mode process that detects events.

Use Windows sign-in, disk encryption (for example BitLocker), and physical precautions alongside it.

## 2. Assets and actors

Assets:
- The device itself.
- The user's data on it (SentinelGuard does not protect this).
- Evidence photos (up to 5, in `%LOCALAPPDATA%\SentinelGuard\captures`) and the local event history (`events.db`).
- The PIN (6-12 digits, stored as a salted PBKDF2-SHA256 hash in `pin.json`).

Actors:
- **Opportunistic thief (primary).** Walks up to an unattended laptop in a library or café, grabs it or fiddles with it, and wants to avoid attention. This is the only actor the design targets.
- **Knowledgeable attacker with physical access to an unlocked session.** Knows the app exists and can use Task Manager, the keyboard, and the file system. Partially addressed at best (see section 3).
- **Remote attacker via the update channel.** Could try to ship a malicious update by compromising the GitHub account or release assets.
- **Malware already running as the same user.** Out of scope. A process with the user's rights can kill the app, edit its files and settings, and replace the installed exe, so no user-mode defense in this app can hold against it. Mitigating it is the job of the OS and endpoint security.

## 3. Attacks and limitations

| Attacker action | Current behavior | Residual risk |
|---|---|---|
| Kill the process (Task Manager, `taskkill`) | Nothing. The app is one user-mode process, so no siren sounds and protection ends. Protection state is not persisted on `main`. | High. Trivial for a knowledgeable attacker. **Pending in fix/koruma-kalici:** protection state is written atomically to `%LOCALAPPDATA%\SentinelGuard\protection_state.json`, and after a crash or restart the app re-arms itself at startup; a corrupt file fails closed (protection turns on anyway). This helps only after the app is started again; it does not detect the kill. |
| Sleep, lid close, hibernate | No special handling. Sensor polling stops or is unreliable while the system sleeps. Behavior on resume is **untested**. | High. A thief can close the lid or let the laptop sleep, and an alarm may not sound. |
| Long-press power off | Nothing. The machine powers off and the app stops. | High. Cannot be defended in software. |
| Alt+Tab, Win key, or other shortcuts past the PIN window | The PIN window is fullscreen and topmost, but it is **not a lock screen**. It only silences the siren once the correct PIN is entered. Attackers can switch away from it. | High for anyone who can use the keyboard. They still face the siren, but the siren does not depend on that window staying in front. |
| Win+L (Windows lock screen) | Behavior of sensors and siren while the session is locked is **untested**. | Unknown. Do not rely on it until tested. |
| Disable one sensor on purpose (for example block the camera or disable a USB device) | Only that sensor shuts off; the others keep watching. The siren sounds for sensor failure only if **all** sensors fail (`ALL_SENSORS_FAILED`). | Medium. Each disabled sensor removes one detection path silently from the thief's point of view. |
| Mute or unplug the speakers, or turn the volume down | The siren goes to the configured output. If it is muted or removed, it is not heard. Delivery failure handling exists but cannot make sound come out of a muted device. | High. Alarm delivery is not guaranteed. |
| Offline PIN brute force from a copied `pin.json` | The PIN is 6 digits at minimum (up to 12), hashed with salted PBKDF2-SHA256. In the app, wrong guesses trigger lockouts after the 3rd (5, 10, 20, 40, 60 s). The file is in a user-readable location, so copying it bypasses the lockout. | Medium. A 6-digit PIN has only 1,000,000 values, and PBKDF2 slows guessing only by its iteration count. Use a longer PIN if this matters. |
| Tamper with `events.db` | The file is a plain local database owned by the user. Anyone with access can edit or delete rows. | Local history is not forensic evidence. It is a convenience log only. |
| Replace the exe in the install directory | The installer uses `PrivilegesRequired=lowest` and installs to `%LOCALAPPDATA%\Programs\SentinelGuard`, which the user can write. Anyone running as that user can replace the exe. | Deliberate trade-off: no administrator rights needed to install or update. Residual risk is the same as the same-user malware case. |
| Compromised GitHub account or release | `main` verifies the SHA256 of the downloaded installer, but the hash comes from the same release, so an attacker who controls the release controls both. **Pending in feat/imzali-guncelleme:** updates are signed with ed25519 (`.sig` release asset). The public key is embedded in the app, the private key stays on the developer's machine. Unsigned or invalid updates are not installed, and SHA256 and signature are verified again right before install. | Mitigated by signing once merged. If the private key is stolen, an attacker can sign malicious updates, and installed copies would trust them until a new app version with a new key is installed by other means. If it is lost, the developer cannot publish updates that existing installs accept. A key rotation plan does not exist yet. |
| Photos leave with the stolen laptop | Photos are stored locally only, not uploaded. | If the thief takes the laptop, the photos go with it and can be deleted. They help only if the device is recovered. |
| The 10-second PIN grace window after input detection | The first keyboard or mouse input while armed opens the PIN window for 10 seconds (`PIN_TIMEOUT_SECONDS`). The siren starts only when that time expires. Other events (USB, power, camera) alarm immediately. | Low to medium. A thief gets 10 seconds of quiet before the siren; the owner gets time to enter the PIN. |

### Camera defaults

Camera features (alarm photo, camera-based lift alarm) are on by default on `main`. **Pending in fix/kamera-varsayilan:** they are off by default, so the camera is not opened until the user turns it on. The README privacy text describes the current `main` defaults and will need to be updated when this merges.

## 4. Planned mitigations (design only)

None of these exist in code.

- **Watchdog process with heartbeat. Not implemented.** A second process would receive a heartbeat from the main app while armed. If the heartbeat stops while armed, the watchdog sounds the siren. It can also be killed by the same user, so it raises the effort but does not close the gap. A Windows service running under a different account is a possible later step.
- **Start at login when protection was armed. Not implemented.** The persistence in fix/koruma-kalici restores the state when the app starts, but nothing launches the app at login.
- **Sleep and hibernate handling. Not implemented.** Detect suspend and resume, and decide what the app does (for example alarm on resume while armed, or prevent sleep while armed). Needs testing on real hardware.
- **Optional end-to-end encrypted remote evidence upload. Not implemented.** Photos and events would be encrypted on the device and sent to a destination the user controls, so a stolen laptop does not take the evidence with it. This would change the current privacy promise (no network use apart from updates) and would be opt-in.

## 5. Summary

SentinelGuard raises the chance that someone who touches your laptop attracts attention, which deters casual opportunists. It does not stop a determined or informed person: the app can be killed, the machine can be put to sleep or powered off, the speakers can be muted, and the PIN window is not a lock. Several behaviors (sleep, Win+L, hibernate resume) are untested. Pending branches improve restart persistence, update authenticity, and camera defaults, but none of them changes the basic limit that a single user-mode process cannot protect against someone with local control. Treat it as one extra layer on top of Windows sign-in, disk encryption, and keeping the laptop with you.
