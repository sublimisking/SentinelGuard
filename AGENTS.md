# Rules for AI agents

Sentinel Guard is a Windows alarm for an unattended laptop. It is a deterrent, not a lock. Read [README.md](README.md) for the decisions so far and [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md) before you touch alarm, PIN, update or USB Shield code.

## Commands

```powershell
.venv\Scripts\python -m pytest            # Python tests
Invoke-Pester tests/usbshield             # USB Shield scripts, needs Pester 5.5 or newer
.venv\Scripts\python -m ruff check        # not clean yet, add no new errors
.venv\Scripts\python -m sentinelguard
```

## Behaviour that must not change without my approval

- An error on the alarm path ends in a siren, never in silence. Write the event first, then act.
- One failed sensor is switched off and logged. The others keep watching. If all fail, the siren starts.
- The first cause of an alarm stays the cause. Later events are logged as "during the alarm".
- Camera features are off by default. Photos and events never leave the computer.
- An update is installed only with a valid ed25519 signature and hash, both checked again right before it runs, and never while protection is on.
- While protection is on, a second process waits for the app to end. If the app is killed, the guard sounds the siren and reopens it. If the guard is killed, the app sounds the siren. Turning protection off with the PIN must end the guard without a sound.
- USB Shield fails open: if the app dies, the block lifts. It must never lock users out of their own devices.

## Working rules

- Make the smallest complete change and add no feature nobody asked for.
- A bug fix starts with a test that fails.
- Text the user sees goes into all three files in `assets/locales` (en, de, tr).
- The version lives in `version_manager.APP_VERSION`.
- Tests use fake audio, camera and USB. Passing tests do not prove hardware behaviour: write "not tested on hardware" when that is the case.
- If two reviews in a row reject the same change, stop patching and simplify the design.

## Git

- No direct push to `main`: branch, pull request, green CI. I decide on the merge. Merge commits, no squash.
- A commit subject says what changed and why, for example "Skip UsbShield files in the updater because v0.1.8 picked the wrong installer".
- If a decision changes, update the README in the same pull request.
- Never commit the signing key, personal data or local paths of a developer machine.

Repeated job: [releasing a version](.claude/skills/new-version/SKILL.md).
