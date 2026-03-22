"""Human-like interaction pacing utilities."""

from __future__ import annotations

import random
import time
from typing import Any


def random_pause(min_ms: int = 300, max_ms: int = 1200) -> None:
    """Pause for random duration to mimic human behavior.

    Args:
        min_ms: Minimum delay in milliseconds (default: 300)
        max_ms: Maximum delay in milliseconds (default: 1200)
    """
    delay = random.randint(min_ms, max_ms) / 1000.0
    time.sleep(delay)


def gentle_scroll(
    page: Any,
    pixels: int = 600,
    steps: int = 6,
    min_ms: int = 100,
    max_ms: int = 220,
) -> None:
    """Scroll in small increments with pauses, like a human.

    Args:
        page: Playwright page object
        pixels: Total pixels to scroll (default: 600)
        steps: Number of scroll steps (default: 6)
        min_ms: Min delay between scroll steps (default: 100)
        max_ms: Max delay between scroll steps (default: 220)
    """
    if steps <= 0:
        return

    # Check if page has mouse attribute (skip for stub/mock objects)
    if not hasattr(page, 'mouse') or not hasattr(page.mouse, 'wheel'):
        return

    chunk = pixels // steps
    for _ in range(steps):
        page.mouse.wheel(0, chunk)
        random_pause(min_ms, max_ms)


def move_mouse_box(
    page: Any,
    x: int,
    y: int,
    width: int,
    height: int,
) -> None:
    """Move mouse with randomized steps to avoid robotic linear motion.

    Args:
        page: Playwright page object
        x: Top-left x coordinate of the box
        y: Top-left y coordinate of the box
        width: Width of the box
        height: Height of the box
    """
    target_x = x + max(3, width // 2)
    target_y = y + max(3, height // 2)
    page.mouse.move(target_x, target_y, steps=random.randint(6, 18))
