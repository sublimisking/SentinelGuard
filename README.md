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
