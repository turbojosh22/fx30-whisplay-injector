# FX30 Whisplay injector

A quick Pi Zero 2 W frontend for [ArcaneLantern/fx30-open-gate-test](https://github.com/ArcaneLantern/fx30-open-gate-test) using the [PiSugar Whisplay HAT](https://github.com/PiSugar/Whisplay) and a PiSugar 3 battery.

This is an early alpha built in a few hours with AI assistance. I wanted a small pocket box that runs the 1-plug 5.7K and 4K open-gate scripts on my FX30 (firmware 6.01) without carrying a laptop. Think of it as a temporary stopgap while upstream development is still moving fast.

![FX30 injector menu](docs/images/01-menu.jpg)

## Photos

| Connected (`USB READY`) | Running check |
| --- | --- |
| ![Connected to FX30](docs/images/02-usb-ready.jpg) | ![Running check on FX30](docs/images/04-injecting.jpg) |

| Side button | Finished (`5.7K READY!`) |
| --- | --- |
| ![Holding the side button](docs/images/03-button.jpg) | ![5.7K ready screen](docs/images/05-done.jpg) |

Stock 16:9 framing vs. 3:2 open gate after running the 5.7K mode:

| Before (16:9) | After (3:2) |
| --- | --- |
| ![Before 16:9](docs/images/06-before-16x9.jpg) | ![After 3:2](docs/images/07-after-3x2.jpg) |

## How it works

This repo contains only the Whisplay UI, button handler, udev rule, and systemd unit. It does not bundle or modify any of ArcaneLantern's camera payloads or scripts. You clone `fx30-open-gate-test` separately onto the Pi, and `injector.py` runs the unmodified `fx30_apply.py` and `fx30_run.py` scripts from there (requires commit `69fbfcc` or newer for 1-plug mode).

Before starting a live run, `injector.py` detaches the Linux `usb-storage` kernel driver from the camera, feeds `6.01` and `YES` to `fx30_apply.py`, and tracks each step (`CHK`, `K5`, `K16`, `K19`, `S16`) on the 280x240 landscape screen and RGB LED.

Everything stays in camera RAM. Pulling the FX30 battery with USB unplugged resets the camera to stock. Expect rough edges and use at your own risk.

## Hardware

- Raspberry Pi Zero 2 W on Raspberry Pi OS or Debian
- [PiSugar Whisplay HAT](https://github.com/PiSugar/Whisplay)
- PiSugar 3 battery (optional, for untethered use)
- Micro-USB OTG host adapter (micro-USB male to USB-A female) plus a USB-A to USB-C data cable

Use the Pi Zero's inner `USB` port (closest to mini-HDMI). Passive micro-USB male to USB-C female adapters will not trigger USB-C host mode with a C-to-C cable, so stick to an OTG USB-A adapter and an A-to-C data cable.

## Controls

The whole UI uses the single Whisplay side button. Tap to move to the next mode (`5.7K Open Gate`, `4K Open Gate`, `Read-Only Check`, `Self-Test (Sim)`). Hold for about 0.65 seconds to run the selected mode.

## Setup

Install the [PiSugar Whisplay](https://github.com/PiSugar/Whisplay) runtime into `~/Whisplay`, then install the Python dependencies:

```bash
sudo apt-get update && sudo apt-get install -y python3-usb python3-pycryptodome python3-pil
```

Clone the upstream FX30 kit and this repo into your home directory:

```bash
cd ~
git clone https://github.com/ArcaneLantern/fx30-open-gate-test.git
git clone https://github.com/turbojosh22/fx30-whisplay-injector.git
```

Install the udev rule so non-root `libusb` can open the camera, and enable the systemd service (change `User=` and the paths in `systemd/fx30-injector.service` if your username is not `pi`):

```bash
sudo cp ~/fx30-whisplay-injector/systemd/99-sony-fx30.rules /etc/udev/rules.d/
sudo chmod 0644 /etc/udev/rules.d/99-sony-fx30.rules
sudo udevadm control --reload-rules

sudo cp ~/fx30-whisplay-injector/systemd/fx30-injector.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fx30-injector.service
```

## Updating upstream and adding modes

Pull new upstream updates inside `~/fx30-open-gate-test`:

```bash
cd ~/fx30-open-gate-test && git pull --ff-only
```

Menu items are defined in `FX30_MODES` inside `fx30_modes.py`. Adding a future mode like 30p is just adding another `FX30Mode` entry there.

## Credits

- [ArcaneLantern/fx30-open-gate-test](https://github.com/ArcaneLantern/fx30-open-gate-test) for all of the FX30 reverse engineering, patching scripts, and safety checks
- [PiSugar/Whisplay](https://github.com/PiSugar/Whisplay) for the display and button driver
