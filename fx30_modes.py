"""Declarative FX30 RAM-hack mode registry for the Whisplay FX30 Injector.

To wire in a new upstream mode later (e.g. 30p, XAVC S-I, PAL 50p):
just append a new `FX30Mode` entry to `FX30_MODES` below!
The Whisplay frontend automatically renders and scrolls all registered modes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

KIT_DIR = os.path.expanduser("~/fx30-open-gate-test")
APPLY_SCRIPT = os.path.join(
    KIT_DIR, "windows", "tools", "camera_tests", "CT6_memory_read_check", "fx30_apply.py"
)
RUN_SCRIPT = os.path.join(
    KIT_DIR, "windows", "tools", "camera_tests", "CT6_memory_read_check", "fx30_run.py"
)


@dataclass(frozen=True)
class FX30Mode:
    id: str
    title: str
    subtitle: str
    badge: str
    accent: tuple[int, int, int]
    script: str
    args: tuple[str, ...]
    stdin_text: Optional[str]
    steps: tuple[str, ...]
    done_title: str
    done_hint: str


FX30_MODES: tuple[FX30Mode, ...] = (
    FX30Mode(
        id="og_57k_24p",
        title="5.7K Open Gate",
        subtitle="5760x3840 · 24p · 300M",
        badge="5.7K",
        accent=(249, 115, 22),  # Cinema orange
        script=APPLY_SCRIPT,
        args=("apply", "--57"),
        stdin_text="6.01\nYES\n",
        steps=("check", "K5", "K16", "K19", "S16"),
        done_title="5.7K READY!",
        done_hint="Unplug USB · Movie · 24p 100M",
    ),
    FX30Mode(
        id="og_4k_24p",
        title="4K Open Gate",
        subtitle="3840x2560 · 24p · 100M",
        badge="4K",
        accent=(56, 189, 248),  # Cyan
        script=APPLY_SCRIPT,
        args=("apply",),
        stdin_text="6.01\nYES\n",
        steps=("check", "L5", "L16", "L19", "S16"),
        done_title="4K OG READY!",
        done_hint="Unplug USB · Movie · 24p",
    ),
    FX30Mode(
        id="check_readonly",
        title="Read-Only Check",
        subtitle="Verify VERDICT READY",
        badge="CHK",
        accent=(167, 139, 250),  # Violet
        script=RUN_SCRIPT,
        args=("check", "--go", "--firmware-shown", "6.01"),
        stdin_text=None,
        steps=("check",),
        done_title="VERDICT READY",
        done_hint="Camera is stock & ready",
    ),
    FX30Mode(
        id="selftest_57k",
        title="Self-Test (Sim)",
        subtitle="Offline · No USB",
        badge="SIM",
        accent=(52, 211, 153),  # Emerald
        script=APPLY_SCRIPT,
        args=("apply", "--57", "--selftest"),
        stdin_text=None,
        steps=("check", "K5", "K16", "K19", "S16"),
        done_title="SELF-TEST OK",
        done_hint="5-step simulation passed!",
    ),
)
