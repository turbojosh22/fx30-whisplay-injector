"""Shared Whisplay hardware wrapper and single-button gesture recognizer."""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from typing import Optional

from PIL import Image

WHISPLAY_RUNTIME = os.path.expanduser("~/Whisplay/runtime")
if WHISPLAY_RUNTIME not in sys.path:
    sys.path.insert(0, WHISPLAY_RUNTIME)

from whisplay_client import create_whisplay_hardware


_BYTE_VALUES = bytes(range(256))
_RED_HIGH = bytes.maketrans(_BYTE_VALUES, bytes(v & 0xF8 for v in range(256)))
_GREEN_HIGH = bytes.maketrans(_BYTE_VALUES, bytes(v >> 5 for v in range(256)))
_GREEN_LOW = bytes.maketrans(_BYTE_VALUES, bytes((v & 0x1C) << 3 for v in range(256)))
_BLUE_LOW = bytes.maketrans(_BYTE_VALUES, bytes(v >> 3 for v in range(256)))


class WhisplayDisplay:
    """Fast RGB565 frame output and RGB LED control for the Whisplay HAT."""

    WIDTH = 240
    HEIGHT = 280

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.board = create_whisplay_hardware(
            app_id="fx30-injector",
            display_name="FX30 Injector",
            icon="FX30",
            persist=False,
            use_daemon_default_log=True,
        )
        self._configure_stable_backlight()
        self.set_rgb(0, 0, 0)

    def _configure_stable_backlight(self) -> None:
        set_mode = getattr(self.board, "set_backlight_mode", None)
        if callable(set_mode):
            set_mode(False)
        self.board.set_backlight(100)

    @staticmethod
    def _rgb565_bytes(image: Image.Image) -> bytes:
        rgb = image if image.mode == "RGB" else image.convert("RGB")
        # Landscape 280x240 UI -> rotate 90 degrees clockwise into native 240x280 panel
        if rgb.size == (WhisplayDisplay.HEIGHT, WhisplayDisplay.WIDTH):
            rgb = rgb.transpose(Image.Transpose.ROTATE_270)
        elif rgb.size != (WhisplayDisplay.WIDTH, WhisplayDisplay.HEIGHT):
            rgb = rgb.resize((WhisplayDisplay.WIDTH, WhisplayDisplay.HEIGHT))
        raw = rgb.tobytes()
        r = raw[0::3]
        g = raw[1::3]
        b = raw[2::3]
        high = bytes(a | b_ for a, b_ in zip(r.translate(_RED_HIGH), g.translate(_GREEN_HIGH)))
        low = bytes(a | b_ for a, b_ in zip(g.translate(_GREEN_LOW), b.translate(_BLUE_LOW)))
        out = bytearray(len(high) * 2)
        out[0::2] = high
        out[1::2] = low
        return bytes(out)

    def show(self, image: Image.Image) -> None:
        pixel_data = self._rgb565_bytes(image)
        with self._lock:
            self.board.draw_image(0, 0, self.WIDTH, self.HEIGHT, pixel_data)

    def clear(self) -> None:
        with self._lock:
            self.board.fill_screen(0)

    def set_brightness(self, brightness: int) -> None:
        with self._lock:
            self.board.set_backlight(int(brightness))

    def set_rgb(self, r: int, g: int, b: int) -> None:
        with self._lock:
            try:
                self.board.set_rgb(int(r), int(g), int(b))
            except Exception:
                pass

    def cleanup(self) -> None:
        with self._lock:
            try:
                self.board.set_rgb(0, 0, 0)
            except Exception:
                pass
            try:
                self.board.fill_screen(0)
                self.board.set_backlight(0)
            except Exception:
                pass
            try:
                self.board.cleanup()
            except Exception:
                pass


class ButtonGestureEngine:
    """Converts single-button press/release into clean 'tap' and 'hold' events.

    A 'hold' fires as soon as the button has been held for `hold_sec` so the
    user gets immediate visual/LED feedback without guessing release timing.
    """

    def __init__(
        self,
        display: WhisplayDisplay,
        event_queue: "queue.Queue[str]",
        hold_sec: float = 0.65,
        debounce_sec: float = 0.04,
    ) -> None:
        self._display = display
        self._queue = event_queue
        self._hold_sec = hold_sec
        self._debounce_sec = debounce_sec
        self._lock = threading.Lock()
        self._pressed_at: Optional[float] = None
        self._hold_fired = False
        self._timer: Optional[threading.Timer] = None
        self._last_release_at = 0.0

        display.board.on_button_press(self._on_press)
        display.board.on_button_release(self._on_release)

    def _on_press(self) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._last_release_at < self._debounce_sec:
                return
            if self._pressed_at is not None:
                return
            self._pressed_at = now
            self._hold_fired = False
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self._hold_sec, self._fire_hold)
            self._timer.daemon = True
            self._timer.start()

    def _fire_hold(self) -> None:
        with self._lock:
            if self._pressed_at is None or self._hold_fired:
                return
            self._hold_fired = True
        self._queue.put("hold")

    def _on_release(self) -> None:
        now = time.monotonic()
        emit_tap = False
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._pressed_at is not None:
                held = now - self._pressed_at
                if not self._hold_fired and held >= self._debounce_sec:
                    emit_tap = True
            self._pressed_at = None
            self._hold_fired = False
            self._last_release_at = now
        if emit_tap:
            self._queue.put("tap")

    def stop(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
