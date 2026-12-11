# SentinelGuard Threat Model

Status: describes `main` as of 2026-12-11. Items marked **pending in branch X** are implemented on a branch that is not merged yet and are not part of any release. Items marked **untested** have not been verified on real hardware.

## 1. Scope and goal

SentinelGuard is a deterrent, not a prevention tool. It aims to make taking an unattended laptop noisy and conspicuous in places such as libraries and cafés. It does not stop anyone from taking, opening, wiping, or using the device.

"Protected" means only this: the app is running, protection is armed, and at least one sensor (USB, power adapter, keyboard/mouse input, camera) is still being watched. What happens on an event depends on the sensor. A USB or power-adapter event starts the siren immediately. The first keyboard or mouse input opens a 10-second PIN window and starts the siren only if no correct PIN arrives in time. While that PIN window is open, camera checks are paused, and further input events are ignored. It does not mean the device is locked, the data is encrypted, or the alarm is guaranteed to sound. The siren runs in the same user-mode process that detects events.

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
| Kill the process (Task Manager, `taskkill`) | Nothing. The app is one user-mode process, so no siren sounds and protection ends. Protection state is not persisted on `main`. | High. Trivial for a knowledgeable attacker. **Pending in fix/koruma-kalici:** protection state is written atomically to `%LOCALAPPDATA%\SentinelGuard\protection_state.json`. At the next app start it tries to re-arm if the file says armed; if the file is unreadable or invalid, it logs `PROTECTION_STATE_CORRUPT` and still tries to arm (fail-closed intent). The attempt can fail: if the PIN record cannot be locked or no sensor starts, arming is aborted (`ARM_FAILED`) and protection stays off. It does not detect the kill, and nothing starts the app by itself. |
| Sleep, lid close, hibernate | No special handling. Sensor polling stops or is unreliable while the system sleeps. Behavior on resume is **untested**. | High. A thief can close the lid or let the laptop sleep, and an alarm may not sound. |
| Long-press power off | Nothing. The machine powers off and the app stops. | High. Cannot be defended in software. |
| Alt+Tab, Win key, or other shortcuts past the PIN window | The PIN window is fullscreen and topmost, but it is **not a lock screen**. A correct PIN disarms protection completely and stops the siren; the window does not block the desktop. Whether Alt+Tab or the Win key can switch away from the window, and what the siren does then, is **untested**. | Unknown to high. Treat the window as a PIN prompt, not as access control. |
| Win+L (Windows lock screen) | Behavior of sensors and siren while the session is locked is **untested**. | Unknown. Do not rely on it until tested. |
| Disable one sensor on purpose (for example block the camera or disable a USB device) | If a sensor fails while armed, only that sensor is shut off and a `SENSOR_FAILED` entry goes to the event history; the others keep watching. The siren for sensor failure (`ALL_SENSORS_FAILED`) sounds only if **all** sensors have failed. If the camera lift alarm is on, covering the lens or a very dark or flat image raises `CAMERA_OBSTRUCTED` and sounds the siren (thresholds not validated on real cameras, per `docs/NEXT-STEPS.md`). | Medium. A failed sensor removes one detection path, and the only notice is in the event history, which a thief will not read. |
| Mute, turn down, or remove the speakers | When the siren starts, the app tries to select the chosen speaker, clear mute, and set the master volume to 100%, and it re-checks this while the siren plays, so muting or turning the volume down at the keyboard is partly undone. If Windows audio control fails, it records `ALARM_DEGRADED` and plays what it can (siren WAV, then a fallback beep, then a system alert sound); `ALARM_FAILED` is recorded if nothing plays. If the audio device is physically unplugged or disabled, whether any sound is produced is **untested**. | High. Alarm delivery is not guaranteed. |
| Offline PIN brute force from a copied `pin.json` | The PIN is 6 digits at minimum (up to 12), hashed with salted PBKDF2-SHA256. In the app, the first 3 wrong attempts are free; from the 4th wrong attempt a lockout starts (5, 10, 20, 40, then 60 s). A copied file is attacked outside the app, so the lockout does not apply. | Medium. A 6-digit PIN has only 1,000,000 values, and PBKDF2 slows guessing only by its iteration count. Use a longer PIN if this matters. |
| Tamper with `events.db` | The file is a plain local database owned by the user. Anyone with access can edit or delete rows. | Local history is not forensic evidence. It is a convenience log only. |
| Replace the exe in the install directory | The installer uses `PrivilegesRequired=lowest` and installs to `%LOCALAPPDATA%\Programs\SentinelGuard`, which the user can write. Anyone running as that user can replace the exe. | Deliberate trade-off: no administrator rights needed to install or update. Residual risk is the same as the same-user malware case. |
| Compromised GitHub account or release | `main` verifies the SHA256 of the downloaded installer, but the hash comes from the same release, so an attacker who controls the release controls both. **Pending in feat/imzali-guncelleme:** updates are signed with ed25519 (`.sig` release asset); the public key is embedded in the app and the private key stays on the developer's machine. Unsigned or invalid updates are not installed, and SHA256 and signature are verified again right before install. | Mitigated by signing once merged. The branch's `docs/RELEASE-SIGNING.md` describes the key lifecycle. Key change is done with a transition release signed with the old key that carries the new public key. If the key is lost, old clients reject new updates until that route is available. If the key leaks, the transition release still has to be signed with the leaked key, so until the transition completes old clients also accept updates the attacker signs; the document plans a manual clean reinstall (new Setup.exe with the new public key) announced to users. |
| Photos leave with the stolen laptop | Photos are stored locally only, not uploaded. | If the thief takes the laptop, the photos go with it and can be deleted. They help only if the device is recovered. |
| The 10-second PIN grace window after input detection | The first keyboard or mouse input while armed opens the PIN window for 10 seconds (`PIN_TIMEOUT_SECONDS`). The siren starts only when that time expires without a correct PIN. During the window, camera checks are paused and more input is ignored, but a USB or power-adapter event still starts the siren immediately. | Low to medium. A thief gets up to 10 seconds of quiet after the first touch; the owner gets time to enter the PIN. |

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
