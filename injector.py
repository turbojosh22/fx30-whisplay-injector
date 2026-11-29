#!/usr/bin/env python3
"""Dedicated FX30 Open Gate Pocket Injector for Pi Zero 2 W + Whisplay HAT.

Single-button UX:
  - TAP:  Cycle through registered FX30 RAM-hack modes (auto-scrolls for N modes)
  - HOLD: Run the selected mode (1-plug upstream Python engine)
"""

from __future__ import annotations

import glob
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from fx30_modes import FX30_MODES, FX30Mode, KIT_DIR
from hardware import ButtonGestureEngine, WhisplayDisplay

W, H = 280, 240
SONY_VID = "054c"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def is_sony_usb_present() -> bool:
    for path in glob.glob("/sys/bus/usb/devices/*/idVendor"):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                if fh.read().strip().lower() == SONY_VID:
                    return True
        except OSError:
            continue
    return False


def detach_sony_kernel_driver() -> None:
    """Detach Linux usb-storage from a Sony Mass Storage camera before libusb runs."""
    try:
        import usb.core

        for dev in usb.core.find(find_all=True, idVendor=0x054C):
            try:
                if dev.is_kernel_driver_active(0):
                    dev.detach_kernel_driver(0)
            except Exception:
                pass
    except Exception:
        pass


class FX30InjectorApp:
    def __init__(self) -> None:
        self.display = WhisplayDisplay()
        self.events: "queue.Queue[str]" = queue.Queue()
        self.button = ButtonGestureEngine(self.display, self.events)

        self._lock = threading.Lock()
        self._running = True
        self._selected = 0
        self._state = "menu"  # "menu" | "running" | "done" | "error"
        self._dirty = True
        self._usb_ok = is_sony_usb_present()
        self._last_usb_poll = 0.0

        self._active_mode: Optional[FX30Mode] = None
        self._step_labels: tuple[str, ...] = FX30_MODES[0].steps
        self._step_status: dict[str, str] = {}
        self._status_line = ""
        self._detail_line = ""
        self._result_title = ""
        self._result_hint = ""

    # ------------------------------------------------------------------ input

    def _handle_event(self, ev: str) -> None:
        with self._lock:
            state = self._state
            if state == "running":
                return  # Never interrupt an active RAM patch
            if state in ("done", "error"):
                self._state = "menu"
                self._dirty = True
                self._sync_menu_led()
                return
            if ev == "tap":
                self._selected = (self._selected + 1) % len(FX30_MODES)
                self._dirty = True
                self._sync_menu_led()
                return
            if ev == "hold":
                mode = FX30_MODES[self._selected]
        self._start_mode(mode)

    def _sync_menu_led(self) -> None:
        r, g, b = FX30_MODES[self._selected].accent
        self.display.set_rgb(r // 12, g // 12, b // 12)

    # ------------------------------------------------------------------ runner

    def _start_mode(self, mode: FX30Mode) -> None:
        if not os.path.isfile(mode.script):
            with self._lock:
                self._state = "error"
                self._step_labels = mode.steps
                self._step_status = {s: "fail" for s in mode.steps}
                self._result_title = "KIT MISSING"
                self._detail_line = "~/fx30-open-gate-test missing"
                self._result_hint = "Clone upstream kit to ~"
                self._dirty = True
            self.display.set_rgb(180, 0, 0)
            return

        with self._lock:
            self._active_mode = mode
            self._state = "running"
            self._step_labels = mode.steps
            self._step_status = {s: "pending" for s in mode.steps}
            self._status_line = f"Starting {mode.badge}..."
            self._detail_line = mode.title
            self._dirty = True

        self.display.set_rgb(200, 110, 0)
        threading.Thread(target=self._run_worker, args=(mode,), daemon=True).start()

    def _run_worker(self, mode: FX30Mode) -> None:
        cmd = [sys.executable, "-I", "-B", "-u", mode.script, *mode.args]
        step_re = re.compile(r"Step\s+\d+\s+of\s+\d+:\s+([A-Za-z0-9_]+)")
        current_step: Optional[str] = None
        last_error = ""
        confirmed_ok = False
        saw_error = False
        is_selftest = "--selftest" in mode.args
        is_check_only = mode.id == "check_readonly"

        try:
            if "--selftest" not in mode.args and "--dry-run" not in mode.args:
                detach_sony_kernel_driver()
            proc = subprocess.Popen(
                cmd,
                cwd=KIT_DIR,
                stdin=subprocess.PIPE if mode.stdin_text else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            if mode.stdin_text and proc.stdin is not None:
                try:
                    proc.stdin.write(mode.stdin_text)
                    proc.stdin.flush()
                    proc.stdin.close()
                except OSError:
                    pass

            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue

                with self._lock:
                    m = step_re.search(line)
                    if m:
                        step_name = m.group(1)
                        if step_name in self._step_status:
                            if current_step and self._step_status.get(current_step) == "running":
                                self._step_status[current_step] = "done"
                            current_step = step_name
                            self._step_status[step_name] = "running"
                            self._status_line = f"Step: {step_name}"
                    elif "Switching to service mode" in line:
                        self._status_line = "Switching USB mode..."
                    elif "Authenticating" in line:
                        self._status_line = "Authenticating..."
                    elif "VERDICT READY" in line:
                        if "check" in self._step_status:
                            self._step_status["check"] = "done"
                        if is_check_only:
                            confirmed_ok = True
                        self._status_line = "VERDICT READY"
                    elif "VERDICT NOT READY" in line:
                        if "check" in self._step_status:
                            self._step_status["check"] = "fail"
                        saw_error = True
                        last_error = "NOT READY: pull battery 10s"
                        self._status_line = "VERDICT NOT READY"
                    elif "All " in line and "steps in one connection:" in line:
                        confirmed_ok = True
                    elif is_selftest and "every check passed" in line:
                        confirmed_ok = True
                    elif "OUTCOME: DONE" in line or (line.startswith("Step ") and line.endswith(": done")):
                        if current_step and current_step in self._step_status:
                            self._step_status[current_step] = "done"
                    elif "No Sony camera" in line or "no camera" in line.lower() or "libusb sees 0 Sony" in line:
                        saw_error = True
                        last_error = "No FX30 detected on USB"
                    elif (
                        "StopTest:" in line
                        or line.startswith("STOPPED")
                        or line.startswith("FAIL ")
                        or "Nothing was sent." in line
                    ):
                        saw_error = True
                        if not last_error:
                            last_error = line[:42]

                    self._detail_line = line[:32]
                    self._dirty = True

            rc = proc.wait()
            succeeded = (rc == 0) and confirmed_ok and (not saw_error)

            with self._lock:
                if succeeded:
                    for k in self._step_status:
                        self._step_status[k] = "done"
                    self._state = "done"
                    self._result_title = mode.done_title
                    self._result_hint = mode.done_hint
                else:
                    if current_step and self._step_status.get(current_step) == "running":
                        self._step_status[current_step] = "fail"
                    else:
                        for k in self._step_status:
                            if self._step_status[k] == "pending":
                                self._step_status[k] = "fail"
                                break
                    self._state = "error"
                    self._result_title = "STOPPED"
                    self._detail_line = last_error or f"Stopped (rc={rc})"
                    self._result_hint = "Check USB · cold boot 10s"
                self._dirty = True

            self.display.set_rgb(0, 180, 40) if succeeded else self.display.set_rgb(200, 0, 0)

        except Exception as exc:
            with self._lock:
                self._state = "error"
                self._result_title = "ERROR"
                self._detail_line = str(exc)[:32]
                self._result_hint = "Tap to return to menu"
                self._dirty = True
            self.display.set_rgb(200, 0, 0)

    # ------------------------------------------------------------------ render

    def _render_if_needed(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            self._dirty = False
            state = self._state
            selected = self._selected
            usb_ok = self._usb_ok
            labels = self._step_labels
            statuses = dict(self._step_status)
            status_line = self._status_line
            detail_line = self._detail_line
            result_title = self._result_title
            result_hint = self._result_hint

        if state == "menu":
            img = self._draw_menu(selected, usb_ok)
        elif state == "running":
            img = self._draw_running(labels, statuses, status_line, detail_line)
        else:
            img = self._draw_result(state == "done", labels, statuses, result_title, detail_line, result_hint)
        self.display.show(img)

    def _draw_menu(self, selected: int, usb_ok: bool) -> Image.Image:
        img = Image.new("RGB", (W, H), (11, 14, 20))
        draw = ImageDraw.Draw(img)

        f_hdr = _font(FONT_BOLD, 13)
        f_badge = _font(FONT_MONO, 10)
        f_title = _font(FONT_BOLD, 13)
        f_sub = _font(FONT_REG, 10)
        f_hint = _font(FONT_BOLD, 11)

        # Header (landscape 280x240)
        draw.rectangle((0, 0, W, 34), fill=(18, 22, 32))
        draw.line((0, 34, W, 34), fill=(36, 44, 62), width=1)
        draw.text((12, 9), "FX30 INJECTOR", font=f_hdr, fill=(249, 115, 22))
        if usb_ok:
            draw.rounded_rectangle((194, 8, 270, 26), radius=9, fill=(20, 83, 45))
            draw.text((203, 11), "USB READY", font=f_badge, fill=(134, 239, 172))
        else:
            draw.rounded_rectangle((204, 8, 270, 26), radius=9, fill=(30, 38, 54))
            draw.text((214, 11), "NO USB", font=f_badge, fill=(148, 163, 184))

        # Scrollable window: up to 4 mode cards visible at once
        max_visible = 4
        total = len(FX30_MODES)
        start = 0 if total <= max_visible else max(0, min(selected - 1, total - max_visible))
        visible = FX30_MODES[start : start + max_visible]

        y = 40
        row_h = 38
        gap = 4
        for offset, mode in enumerate(visible):
            idx = start + offset
            is_sel = idx == selected
            bg = (28, 35, 52) if is_sel else (16, 20, 29)
            outline = mode.accent if is_sel else (30, 37, 52)

            draw.rounded_rectangle(
                (10, y, W - 10, y + row_h),
                radius=9,
                fill=bg,
                outline=outline,
                width=2 if is_sel else 1,
            )
            draw.rounded_rectangle(
                (15, y + 7, 19, y + row_h - 7),
                radius=2,
                fill=mode.accent if is_sel else tuple(max(30, c // 2) for c in mode.accent),
            )

            # Badge pill
            bw = max(36, len(mode.badge) * 8 + 10)
            draw.rounded_rectangle(
                (W - 18 - bw, y + 10, W - 18, y + 26),
                radius=6,
                fill=mode.accent if is_sel else (30, 38, 54),
            )
            draw.text(
                (W - 13 - bw, y + 12),
                mode.badge,
                font=f_badge,
                fill=(11, 14, 20) if is_sel else (148, 163, 184),
            )

            draw.text(
                (26, y + 5),
                mode.title[:22],
                font=f_title,
                fill=(255, 255, 255) if is_sel else (203, 213, 225),
            )
            draw.text(
                (26, y + 21),
                mode.subtitle[:30],
                font=f_sub,
                fill=(186, 202, 224) if is_sel else (100, 116, 139),
            )
            y += row_h + gap

        # Scroll indicator dots when > 4 modes exist
        if total > max_visible:
            dot_y = H - 32
            dot_x = (W - total * 10) // 2
            for i in range(total):
                c = (241, 245, 249) if i == selected else (51, 65, 85)
                draw.ellipse((dot_x + i * 10, dot_y, dot_x + i * 10 + 5, dot_y + 5), fill=c)

        # Footer
        draw.rectangle((0, H - 26, W, H), fill=(18, 22, 32))
        draw.line((0, H - 26, W, H - 26), fill=(36, 44, 62), width=1)
        draw.text((16, H - 20), "TAP: Next", font=f_hint, fill=(148, 163, 184))
        draw.text((186, H - 20), "HOLD: Run", font=f_hint, fill=(249, 115, 22))
        return img

    def _draw_stepper(self, draw: ImageDraw.ImageDraw, labels: tuple[str, ...], statuses: dict[str, str], y: int) -> None:
        f_step = _font(FONT_MONO, 10)
        n = max(1, len(labels))
        pad = 18
        step_w = (W - pad * 2) // n
        for i, lbl in enumerate(labels):
            cx = pad + i * step_w + step_w // 2
            st = statuses.get(lbl, "pending")
            fill = {
                "done": (34, 197, 94),
                "running": (245, 158, 11),
                "fail": (239, 68, 68),
            }.get(st, (51, 65, 85))
            draw.ellipse((cx - 10, y, cx + 10, y + 20), fill=fill)
            short = "CHK" if lbl == "check" else lbl
            draw.text((cx - len(short) * 3, y + 24), short, font=f_step, fill=(203, 213, 225))

    def _draw_running(self, labels, statuses, status_line, detail_line) -> Image.Image:
        img = Image.new("RGB", (W, H), (11, 14, 20))
        draw = ImageDraw.Draw(img)
        f_hdr = _font(FONT_BOLD, 14)
        f_big = _font(FONT_BOLD, 17)
        f_mono = _font(FONT_MONO, 10)
        f_sub = _font(FONT_REG, 11)

        draw.rectangle((0, 0, W, 36), fill=(45, 28, 10))
        draw.text((16, 10), "INJECTING FX30...", font=f_hdr, fill=(251, 191, 36))
        self._draw_stepper(draw, labels, statuses, y=50)

        draw.rounded_rectangle((12, 98, W - 12, 196), radius=12, fill=(18, 23, 34), outline=(51, 65, 85))
        draw.text((22, 110), status_line[:26], font=f_big, fill=(255, 255, 255))
        draw.text((22, 142), detail_line[:36], font=f_mono, fill=(148, 163, 184))
        draw.text((22, 168), "Keep camera ON & plugged in", font=f_sub, fill=(251, 191, 36))
        draw.text((64, H - 24), "1-Plug Session Active", font=f_sub, fill=(100, 116, 139))
        return img

    def _draw_result(self, ok, labels, statuses, title, detail_line, hint) -> Image.Image:
        img = Image.new("RGB", (W, H), (11, 14, 20))
        draw = ImageDraw.Draw(img)
        f_big = _font(FONT_BOLD, 21)
        f_sub = _font(FONT_BOLD, 12)
        f_mono = _font(FONT_MONO, 10)
        f_hint = _font(FONT_BOLD, 11)

        banner_bg = (16, 62, 36) if ok else (78, 18, 24)
        banner_fg = (134, 239, 172) if ok else (252, 165, 165)
        draw.rectangle((0, 0, W, 50), fill=banner_bg)
        draw.text((16, 13), title[:18], font=f_big, fill=banner_fg)
        self._draw_stepper(draw, labels, statuses, y=62)

        draw.rounded_rectangle((12, 112, W - 12, 198), radius=12, fill=(18, 23, 34), outline=banner_fg)
        draw.text((20, 126), hint[:34], font=f_sub, fill=(241, 245, 249))
        if not ok:
            draw.text((20, 156), detail_line[:36], font=f_mono, fill=(252, 165, 165))
        else:
            draw.text((20, 156), "RAM-only · Battery pull resets", font=f_mono, fill=(148, 163, 184))

        draw.rectangle((0, H - 26, W, H), fill=(18, 22, 32))
        draw.text((76, H - 20), "TAP or HOLD: Menu", font=f_hint, fill=(148, 163, 184))
        return img

    # ------------------------------------------------------------------ main

    def run(self) -> None:
        def _stop(_signum, _frame):
            self._running = False

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        try:
            self._sync_menu_led()
            self._render_if_needed()
            while self._running:
                try:
                    ev = self.events.get(timeout=0.1)
                    self._handle_event(ev)
                except queue.Empty:
                    pass

                now = time.monotonic()
                if now - self._last_usb_poll >= 1.5:
                    self._last_usb_poll = now
                    usb_now = is_sony_usb_present()
                    with self._lock:
                        if usb_now != self._usb_ok:
                            self._usb_ok = usb_now
                            if self._state == "menu":
                                self._dirty = True

                self._render_if_needed()
        finally:
            self.button.stop()
            self.display.cleanup()


if __name__ == "__main__":
    FX30InjectorApp().run()
