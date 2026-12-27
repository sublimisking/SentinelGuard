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

Curious how it got here? I also wrote down [what did not work](#what-did-not-work) and [how I work with AI agents](#working-with-ai-agents).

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

- Ending the app in Task Manager sets off the siren and brings the app back with the PIN window. The guard needs a few seconds to start after you turn protection on. Someone who ends both at the same moment still gets silence.
- Closing the lid sets off the siren, but if Windows then puts the laptop to sleep the sound stops until it wakes up. Holding the power button stops everything.
- The PIN window is not a lock screen.
- With the lift alarm on, a room that goes completely dark also sets off the siren.

Keep using a Windows password and disk encryption. The [threat model](docs/THREAT-MODEL.md) lists each known attack, what the app does about it and what has not been tested.

## Why it is built this way

In a library or café you leave the table for two minutes and the laptop stays there. No program on that laptop can stop someone from carrying it away. I wanted it to be loud instead, which is a problem for anyone who hopes to go unnoticed.

Everything runs on the laptop itself. There is no account and no server, so the alarm works without internet, but the alarm photos are gone if the laptop is stolen.

The app installs without administrator rights, so you can use it on any account you can log in to. For the same reason, anyone sitting at your unlocked laptop can end it.

If the alarm code hits an error, the siren should start anyway. A false alarm is annoying. An alarm that stays silent is useless.

## What did not work

| First attempt | Why I dropped it | What I use now |
|---|---|---|
| The siren played on the chosen speaker and errors were only printed | If that speaker had disappeared, the siren never started and nobody was told | Fallback to other sounds, and failures are written to the event history |
| All sensors were checked in one `try` block | One failing sensor could blind the ones after it | Each sensor fails alone. The siren starts only when none is left |
| Patching the event queue so that it keeps the first alarm cause | Each patch opened a new edge case. After six rejected rounds I stopped patching | I had that part rewritten with a simpler flow: decide, write the event, then act. It passed its first review |
| Lift alarm that compared raw camera images | Switching the light on or off looked like movement | Brightness is matched before comparing |
| Brightness matching alone | A covered lens now looked like a dark room, so covering the camera silenced the alarm | A separate alarm for a covered lens. A room that goes completely dark now triggers it too |
| Alarm photo and lift alarm on by default | A camera that opens without being asked is wrong in a privacy-minded app | Both are off until you turn them on |
| Updates checked with SHA256 only | The hash came from the same release as the file, so a stolen GitHub account could have replaced both | ed25519 signature, with the private key kept off GitHub |
| Locking the whole computer when a USB device appears (considered, never built) | I wanted to stop the new device without locking out its user | USB Shield blocks only hardware Windows has not seen before |
| Reacting to USB arrival messages | Devices blocked by USB Shield never sent one, so there was no alarm | The app compares the list of devices before and after |
| A single process (until v0.1.10) | Ending it in Task Manager ended the alarm, silently | A guard process that waits for the app to end, sounds the siren and reopens the app |
| USB Shield as a second installer (v0.1.8) | The updater picked the wrong file and updates failed, so I withdrew the release | One Setup file that contains both, since v0.1.9 |

## What I tested, and what I did not

On 27 December 2026, 522 tests passed and 1 was skipped on Windows 11. They run against fake audio, camera and USB devices, so they say nothing about real hardware.

The lift alarm fires when 60% (low), 45% (medium) or 30% (high) of the image changes. Low used to be 75% and almost never fired. These numbers are estimates, adjusted by trying and without a proper data set. `tools/camera_probe.py` prints the values for your camera.

I have not measured how often it goes off by mistake in a busy café, how much battery the camera uses, or how loud the siren is on different speakers.

## Known weak spots and what I would do about them

- The guard process runs under the same Windows user, so a script that ends both processes at once wins. A Windows service under another account would be harder to end, but needs administrator rights to install.
- The siren cannot play while the laptop sleeps. The app blocks idle sleep while protection is on, but it does not change what Windows does when you close the lid. Lid, wake-up and the Windows lock screen still need a proper test on several laptops.
- Nothing starts the app after a restart, even if protection was on.
- The camera sees people walking behind the laptop, so the lift alarm may go off for no reason in a busy room. Setting the thresholds properly needs recordings from real cafés and libraries.
- USB Shield was tried on one Windows 11 Home computer. Whether blocked devices always recover on their own afterwards is not confirmed on hardware.
- The alarm photo is lost with a stolen laptop. An optional, encrypted copy somewhere else would solve that.
- `ruff` still finds about 150 old style errors, so CI does not enforce it.

## Working with AI agents

I wrote most of the code and tests with AI agents, mainly Claude Code and in some parts GPT models through Codex. Many commits name the model that worked on them.

What I keep in my own hands is the direction: what the app does, what happens when a sensor fails, how it looks, which design goes in and which one I turn down, and what gets merged or released. The limits the agents have to respect are in [AGENTS.md](AGENTS.md) ([CLAUDE.md](CLAUDE.md) points to it), and there are separate [instructions](.claude/skills/new-version/SKILL.md) for releases.

I do not take passing tests as proof. For larger changes I have a second agent, one that did not write the code, review the work before I merge it. The sensor change in v0.1.4 had 284 passing tests when that review sent it back. One reason was that an error while passing on an alarm did not start the siren.

It did not catch everything. The updater bug in v0.1.8 got through because my release process had no step that tries a real update. Now it has one.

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
