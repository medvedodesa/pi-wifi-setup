import threading
import time
import logging
from typing import Callable

logger = logging.getLogger(__name__)

try:
    import lgpio
    LGPIO_AVAILABLE = True
except ImportError:
    LGPIO_AVAILABLE = False


class ButtonHandler:
    def __init__(self, gpio_pin: int, callback: Callable,
                 long_press_seconds: float = 3.0, debounce_ms: int = 50):
        self.gpio_pin = gpio_pin
        self.callback = callback
        self.long_press_seconds = long_press_seconds
        self.debounce_ms = debounce_ms
        self._thread = None
        self._running = False
        self._press_start = None
        self._triggered = False
        self._chip = None

    def start(self):
        if not LGPIO_AVAILABLE:
            logger.warning("lgpio not available - button handler disabled")
            return
        self._chip = lgpio.gpiochip_open(0)
        lgpio.gpio_claim_input(self._chip, self.gpio_pin, lgpio.SET_PULL_UP)
        self._running = True
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self._chip is not None:
            lgpio.gpiochip_close(self._chip)

    def _monitor_loop(self):
        prev_state = 1

        while self._running:
            time.sleep(self.debounce_ms / 1000)
            current_state = lgpio.gpio_read(self._chip, self.gpio_pin)

            if current_state == 0 and prev_state == 1:
                self._press_start = time.time()
                self._triggered = False

            elif current_state == 0 and self._press_start is not None:
                held_for = time.time() - self._press_start
                if held_for >= self.long_press_seconds and not self._triggered:
                    self._triggered = True
                    threading.Thread(target=self.callback, daemon=True).start()

            elif current_state == 1 and prev_state == 0:
                self._press_start = None

            prev_state = current_state
