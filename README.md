# FX30 Open Gate Pocket Injector (Pi Zero 2 W + Whisplay)

**Status: Early Alpha / Weekend Stopgap** — Thrown together in a few hours with AI assistance so I could field-test [ArcaneLantern/fx30-open-gate-test](https://github.com/ArcaneLantern/fx30-open-gate-test) on my Sony FX30 without carrying a laptop around.

This is just a temporary middle ground while upstream development is still moving fast (waiting on 30p, new modes, or whatever more permanent trigger method they eventually figure out). Sharing it in case anyone else has a Pi Zero 2 W + PiSugar Whisplay lying around and wants a portable 1-button injector.

![FX30 Injector Menu](docs/images/01-menu.jpg)

## In action (1-plug 5.7K Open Gate)

| Plugged in (`USB READY`) | Live injection (`CHK → K5 → K16 → K19 → S16`) |
| --- | --- |
| ![Plugged into FX30](docs/images/02-usb-ready.jpg) | ![Injecting FX30](docs/images/04-injecting.jpg) |

| 1-button hold | Done (`5.7K READY!`) |
| --- | --- |
| ![Holding single side button](docs/images/03-button.jpg) | ![5.7K Ready](docs/images/05-done.jpg) |

### Before (16:9 stock) vs. After (3:2 5.7K Open Gate)

| Before (16:9) | After (3:2 Open Gate) |
| --- | --- |
| ![Before 16:9](docs/images/06-before-16x9.jpg) | ![After 3:2](docs/images/07-after-3x2.jpg) |

## What this does (and doesn't do)

- **Does NOT modify or bundle any camera payloads.** All patching logic, SHA-256 library pins, packet guards, and simulated self-tests come straight from your own clone of [ArcaneLantern/fx30-open-gate-test](https://github.com/ArcaneLantern/fx30-open-gate-test) (requires the `69fbfcc`+ 1-plug update).
- Wraps the unmodified upstream Python scripts (`fx30_apply.py` / `fx30_run.py`) in a single-button 280×240 landscape Whisplay UI, detaches Linux `usb-storage` cleanly, and shows live 5-step progress and RGB LED status.
- Everything remains 100% RAM-only (pulling the FX30 battery with USB unplugged resets the camera to stock). Expect rough edges—use at your own risk.

## Hardware

- Raspberry Pi Zero 2 W (Raspberry Pi OS / Debian)
- [PiSugar Whisplay HAT](https://github.com/PiSugar/Whisplay) (240×280 LCD, RGB LED, single side button)
- PiSugar 3 battery pack (optional, for pocket use)
- **Micro-USB OTG adapter** (`micro-USB male → USB-A female`) + **`USB-A → USB-C` data cable**
  - Plug into the Pi Zero's **inner `USB` data port** (closer to mini-HDMI).
  - Passive `micro-USB male → USB-C female` adapters won't trigger USB-C host mode with a C-to-C cable—you need an OTG USB-A host adapter + A-to-C data cable.

## Controls (single side button)

- **Tap:** Cycle modes (`5.7K Open Gate`, `4K Open Gate`, `Read-Only Check`, `Self-Test (Sim)`)
- **Hold (~0.65s):** Run the highlighted mode

## Setup on a Pi Zero 2 W

1. Install Whisplay runtime (`~/Whisplay`) per [PiSugar/Whisplay](https://github.com/PiSugar/Whisplay), plus `python3-usb`, `python3-pycryptodome`, and `python3-pil`:
   ```bash
   sudo apt-get update && sudo apt-get install -y python3-usb python3-pycryptodome python3-pil
   ```
2. Clone the upstream FX30 kit and this frontend into your home directory:
   ```bash
   cd ~
   git clone https://github.com/ArcaneLantern/fx30-open-gate-test.git
   git clone https://github.com/turbojosh22/fx30-whisplay-injector.git
   ```
3. Install the Sony USB udev rule (so non-root `libusb` can talk to the FX30) and systemd service (edit `User=` / paths in `systemd/fx30-injector.service` if your username isn't `pi`):
   ```bash
   sudo cp ~/fx30-whisplay-injector/systemd/99-sony-fx30.rules /etc/udev/rules.d/
   sudo chmod 0644 /etc/udev/rules.d/99-sony-fx30.rules
   sudo udevadm control --reload-rules

   sudo cp ~/fx30-whisplay-injector/systemd/fx30-injector.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now fx30-injector.service
   ```

## Updating / adding future modes

When upstream adds new modes (like 30p), pull the upstream kit and append a new `FX30Mode` entry to `FX30_MODES` in `fx30_modes.py`:

```bash
cd ~/fx30-open-gate-test && git pull --ff-only
```

## Credits

All of the actual camera work belongs to [ArcaneLantern/fx30-open-gate-test](https://github.com/ArcaneLantern/fx30-open-gate-test). Display/button driver by [PiSugar/Whisplay](https://github.com/PiSugar/Whisplay).
