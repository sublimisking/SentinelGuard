# Sentinal Guard

A Windows laptop security application for libraries, cafés, and shared workspaces. Arm it before you step away: if someone unplugs your charger, connects a USB device, or touches your mouse or keyboard, a loud alarm sounds until the correct PIN is entered.

## Features
- USB connection and disconnection monitoring
- Power adapter disconnection detection
- Mouse and keyboard activity monitoring
- PIN-protected alarm deactivation
- Customizable alarm audio output
- Alarm photo: one camera photo is taken when the alarm starts (off by default; enable in Settings)
- Lift alarm (off by default; enable in Settings): while protection is armed, the camera watches for the laptop being picked up and or its lens being covered, and sounds the siren (sensitivity: Low / Medium / High)
- Local security event history (last 10 events) and a Photos tab
- Automatic updates from GitHub with ed25519 signature + SHA256 verification (see docs/RELEASE-SIGNING.md)

## Privacy
Sentinal Guard works entirely on your computer. It has no accounts, no analytics, and no cloud service.

- **Alarm photos** are taken only when an alarm starts, and only if the camera option is on (Settings > Alarm Photo; off by default). Apart from the lift alarm below, the camera is not used at any other time.
- **Lift alarm**: while protection is armed (and the option is on; Settings > Lift Alarm, off by default), the camera is opened to detect large changes in the image, such as the laptop being lifted or the lens being covered. The video is not recorded, stored, or sent anywhere, and the camera is closed when protection is disarmed. Because a dark or blank image counts as a covered lens, the siren also sounds if the room lights go completely off; Sentinal Guard is designed for well-lit places such as libraries and cafes. Only the alarm photo described above is stored locally.
- Photos are saved locally in `%LOCALAPPDATA%\SentinelGuard\captures`. They are never uploaded or sent anywhere.
- At most **5 photos** are kept. When a sixth is taken, the oldest is deleted automatically.
- You can view and delete photos at any time in the **Photos** tab.
- The **event history** is stored locally in `%LOCALAPPDATA%\SentinelGuard\events.db`. It records only the event type, a short description, and the time. It never stores your PIN, typed keys, or USB device identifiers.
- Your PIN is stored only as a hash on this computer.
- The only network access is the update feature, which asks GitHub for the latest release and downloads the installer when you choose to update. It sends none of your data.

If the camera cannot be opened, check Windows Settings > Privacy & security > Camera and allow desktop apps to use it. Alarm photos may capture people near your laptop, so make sure you comply with the privacy rules that apply where you use it.

## Installation
Download the latest `SentinelGuard-vX.Y.Z-Setup.exe` from the [Releases](https://github.com/sublimisking/SentinelGuard/releases) page, run it, then configure your alarm speaker and security PIN.

## USB Shield (optional, requires admin)
Tick "USB Shield" in the main `SentinelGuard-vX.Y.Z-Setup.exe` (Windows asks for administrator approval). Once installed, later updates keep it up to date, with the same approval prompt. While armed, DenyUnspecified blocks driver installation for any new hardware, including Bluetooth devices and monitors. Already installed devices keep working.

The app renews a shared registry heartbeat every five seconds. Any interactive account can keep the block active or release it. The lease expires after 30 seconds without renewal. The block normally lifts within about 30 seconds after expiry, or up to about 90 seconds if the Loop task is down and the watchdog is running. For immediate recovery, use “USB Shield - Emergency unblock” in the Start menu and approve the administrator prompt. Use “Re-enable” to restart protection.

## Important
Sentinal Guard is a deterrent. It does not replace Windows device security, disk encryption, or physical theft protection. The application can be terminated, and alarm delivery cannot be guaranteed.

See [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md) for what Sentinal Guard does and does not protect against.
