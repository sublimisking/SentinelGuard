<p align="center">
  <img src="assets/icon_256.png" width="112" alt="Sentinel Guard logo">
</p>

<h1 align="center">Sentinel Guard</h1>

<p align="center">
  An alarm for the laptop you leave on the table.<br>
  For Windows, open source, no account and no cloud.
</p>

<p align="center">
  <a href="https://github.com/sublimisking/SentinelGuard/releases/latest"><img src="https://img.shields.io/github/v/release/sublimisking/SentinelGuard" alt="Latest release"></a>
  <a href="https://github.com/sublimisking/SentinelGuard/actions/workflows/ci.yml"><img src="https://github.com/sublimisking/SentinelGuard/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/sublimisking/SentinelGuard" alt="MIT license"></a>
</p>

![Home page with protection on: power, USB and input are being monitored](docs/images/armed.png)

Turn protection on before you step away in a library or café. If someone unplugs the charger, plugs in a USB device or touches the keyboard, a siren sounds until the correct PIN is entered.

**[Download the latest version](https://github.com/sublimisking/SentinelGuard/releases/latest)**

Want to know how it got here? Read [why it is built this way](#why-it-is-built-this-way), including what did not work, and [how AI was used](#how-ai-was-used).

## What sets it off

| Sensor | Trigger | Reaction |
|---|---|---|
| USB | A device is connected or removed | Siren starts at once |
| Power | The charger is unplugged | Siren starts at once |
| Input | Keyboard or mouse is used | You have 10 seconds to enter the PIN, then the siren starts |
| Lift alarm (camera, off by default) | The laptop is moved or the lens is covered | Siren starts at once |

The power sensor only works if the charger was plugged in when you turned protection on. If one sensor fails, the others keep watching. If all of them fail, the siren starts.

## Features

- **PIN:** 6 to 12 digits. Easy PINs such as 123456 are refused, and repeated wrong attempts lead to a waiting time of up to 60 seconds.
- **Siren:** plays on the speaker you choose, at full volume. The app keeps undoing mute and volume changes while it sounds.
- **Your own alarm sounds:** a separate WAV file for each alarm cause.
- **Alarm photo (off by default):** one camera photo when the alarm starts.
- **Event history:** what happened and when, stored on your computer.
- **USB Shield:** blocks new USB devices while protection is on. See [below](#usb-shield).
- **Signed updates:** the app checks an ed25519 signature and a SHA256 hash before it installs an update.
- **Languages:** English, German and Turkish.

![Settings page with the alarm speaker and a separate sound for each alarm cause](docs/images/settings.png)

## Installation

1. Download `SentinelGuard-vX.Y.Z-Setup.exe` from the [latest release](https://github.com/sublimisking/SentinelGuard/releases/latest) and run it. The app itself installs without administrator rights.
2. Keep "Install USB Shield" ticked if you want new USB devices blocked. Windows then asks for administrator approval.
3. Choose your alarm speaker and create a PIN.

The installer has no Windows code-signing certificate, so SmartScreen may show a warning. You can compare the file with the SHA256 value in the release notes.

Later updates are in **Settings > Updates**. Version 0.1.8 cannot update itself; install the current Setup file once by hand.

## USB Shield

USB Shield is an optional part of Setup that needs administrator approval. While protection is on, Windows refuses to install drivers for hardware it has not seen before. This also covers new Bluetooth devices and monitors. Devices that are already installed keep working.

You can switch it on or off in Settings while protection is off. If the app stops running, the block normally ends within about 30 seconds, or up to about 90 seconds in the worst case. To end it yourself, open the Start menu and choose **USB Shield - Emergency unblock**.

## Privacy

Sentinel Guard has no accounts, no analytics and no server. Its data stays in `%LOCALAPPDATA%\SentinelGuard` on your computer.

- **Photos** are taken only when an alarm starts, and only if you turned the option on. The app keeps the last 5. You can view and delete them in the Photos tab.
- **The lift alarm** uses the camera only while protection is on. It compares images in memory and does not record video.
- **The event history** holds the event type, a short description, the time and the path of an alarm photo. The app shows the last 10 events and stores up to 2,000. It never stores your PIN, the keys you type or USB device identifiers.
- **Your PIN** is stored only as a salted hash.
- **Network:** the app contacts GitHub to look for a new version when it starts and when you press Check. It downloads an update only after you confirm.

Alarm photos can show people near your laptop. Follow the privacy rules that apply where you use the app.

## What it cannot do

Sentinel Guard is a deterrent. It makes noise, it does not lock the laptop.

- Anyone who can use your Windows session can end the app in Task Manager, and no siren will sound.
- Closing the lid, sleep mode or holding the power button can stop the alarm.
- The PIN window is not a lock screen.
- With the lift alarm on, a room that goes completely dark also sets off the siren.

Keep using a Windows password and disk encryption. The [threat model](docs/THREAT-MODEL.md) lists each known attack, what the app does about it and what has not been tested.

## Why it is built this way

**The problem.** In a library or café you leave the table for two minutes and the laptop stays there. Software on that laptop cannot stop someone from carrying it away, so Sentinel Guard does not claim to. It makes touching the laptop loud, and that is enough against someone who wants to go unnoticed.

Three choices follow from that:

- **Everything runs locally.** No account and no server, so the alarm also works without internet. The price: evidence photos leave together with a stolen laptop.
- **No administrator rights for the app.** Anyone can install it on their own account. The price: anyone who can use that account can also end the app.
- **Errors become noise.** If alarm code fails, the siren should start. A false alarm is annoying, a silent one makes the app useless.

### What was tried and dropped

| First attempt | Why it was dropped | What replaced it |
|---|---|---|
| The siren played on the chosen speaker and errors were only printed | If that speaker had disappeared, the siren never started and nobody was told | Fallback to other sounds, and failures are written to the event history |
| All sensors were checked in one `try` block | One failing sensor could blind the ones after it | Each sensor fails alone. The siren starts only when none is left |
| Six rounds of patches to keep the first alarm cause | Every patch to the event queue created a new edge case, and review rejected all six | A simpler rewrite: decide, write the event, then act. It passed its first review |
| Lift alarm that compared raw camera images | Switching the light on or off looked like movement | Brightness is matched before comparing |
| Brightness matching alone | A covered lens now looked like a dark room, so covering the camera silenced the alarm | A separate alarm for a covered lens. The price: a room that goes completely dark also triggers it |
| Alarm photo and lift alarm on by default | A camera that opens without being asked is wrong in a privacy-minded app | Both are off until you turn them on |
| Updates checked with SHA256 only | The hash came from the same release as the file, so a stolen GitHub account could have replaced both | ed25519 signature, with the private key kept off GitHub |
| Locking the whole computer when a USB device appears | The goal was to stop the new device, not the owner | USB Shield blocks only hardware Windows has not seen before |
| Reacting to USB arrival messages | Devices blocked by USB Shield never sent one, so there was no alarm | The app compares the list of devices before and after |
| USB Shield as a second installer (v0.1.8) | The updater picked the wrong file and updates failed. The release was withdrawn | One Setup file that contains both, since v0.1.9 |

### What was measured

- **Tests:** 522 passed and 1 skipped on 27 December 2026 (Windows 11). They use fake audio, camera and USB devices, so they check logic, not hardware.
- **Lift alarm thresholds:** the share of the image that has to change is 60% (low), 45% (medium) or 30% (high). An earlier 75% for low almost never fired. These numbers are estimates adjusted by trying them, not the result of a data set. `tools/camera_probe.py` prints the values for your camera.
- **Not measured:** the false alarm rate in a busy café, battery use with the camera on, and how loud the siren is on different speakers.

### Where it is still weak

- The app is a single process. End it and the alarm is gone.
- Sleep, a closed lid and the Windows lock screen have not been tested properly.
- The camera sees people walking behind the laptop. In a busy room the lift alarm may go off for no reason.
- USB Shield was tried on one Windows 11 Home computer. Whether blocked devices always recover on their own afterwards is not confirmed on hardware.
- Much of the code still reports problems with `print`, which is lost in the installed app. `ruff` still finds 185 old style errors, so CI does not enforce it.

### What could be improved next

- A second process that sounds the siren when the first one is ended.
- A defined reaction to sleep and wake-up.
- Real recordings from cafés and libraries to set the camera thresholds with data.
- An optional, encrypted copy of the alarm photo outside the laptop.
- A log file instead of `print`.

## How AI was used

Most of this code was written with AI agents, mainly Claude Code and in some parts GPT models through Codex. Many commits name the model that worked on them.

- **The maintainer decides** what the app should do, what happens when a sensor fails, how it looks, what gets merged and what gets released.
- **The agents** write code and tests, review each other's work and prepare pull requests.
- **The rules** they follow are in [AGENTS.md](AGENTS.md). [CLAUDE.md](CLAUDE.md) only points there. Releasing is a repeated job, so it has its own [instructions](.claude/skills/new-version/SKILL.md).

**How agent code is checked:** tests on every pull request, then for larger changes a review by an agent that did not write the code, then the maintainer's approval. Green tests were not enough: the sensor change of v0.1.4 had 284 passing tests when its reviewer sent it back, among other things because an error while delivering an alarm was not treated as an alarm. The same process also let the v0.1.8 updater bug through, because no step tried a real update. The release instructions now have one.

## Development

You need Windows and Python 3.12 or newer.

```powershell
git clone https://github.com/sublimisking/SentinelGuard.git
cd SentinelGuard
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m sentinelguard.main
.venv\Scripts\python -m pytest
```

| Folder | Content |
|---|---|
| `src/sentinelguard/core` | Alarm logic, PIN, siren, settings, event history |
| `src/sentinelguard/monitors` | USB, power, input and camera sensors |
| `src/sentinelguard/updates` | Update check, download and signature verification |
| `src/sentinelguard/ui` | Windows and pages |
| `installer` | Inno Setup scripts and USB Shield |
| `assets/locales` | Translations, one JSON file per language |

Releases are built with `tools\build_release.ps1` and signed as described in [docs/RELEASE-SIGNING.md](docs/RELEASE-SIGNING.md).

Found a bug or have an idea? [Open an issue](https://github.com/sublimisking/SentinelGuard/issues).

## License

[MIT](LICENSE)
