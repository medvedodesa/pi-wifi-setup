import logging
import subprocess
import time
import threading

from .ap_manager import APManager
from .wifi_connector import WiFiConnector
from .scanner import WiFiScanner
from .web_server import WebServer
from .button_handler import ButtonHandler

logger = logging.getLogger(__name__)


class SetupMode:
    def __init__(
        self,
        button_gpio: int = 17,
        ap_ssid: str = "VendingSetup",
        ap_password: str = None,
        long_press_seconds: float = 3.0,
        wifi_interface: str = "wlan0",
        auto_on_no_credentials: bool = True,
    ):
        self.button_gpio = button_gpio
        self.wifi_interface = wifi_interface
        self.auto_on_no_credentials = auto_on_no_credentials

        self._connector = WiFiConnector(interface=wifi_interface)
        self._scanner = WiFiScanner(interface=wifi_interface)
        self._ap = APManager(ssid=ap_ssid, password=ap_password)
        self._web = WebServer(
            scanner=self._scanner,
            connector=self._connector,
            on_success=self._on_connect_success,
            on_failure=self._on_connect_failure,
        )
        self._button = ButtonHandler(
            gpio_pin=button_gpio,
            callback=self._on_button_long_press,
            long_press_seconds=long_press_seconds,
        )

        self._active = False
        self._result_event = threading.Event()
        self._on_pause = None
        self._on_resume = None

    def has_credentials(self) -> bool:
        return self._connector.has_credentials()

    def start(self, on_pause=None, on_resume=None):
        """Start setup mode manager.

        Launches the button listener and, if auto_on_no_credentials is True
        and no WiFi credentials are saved, immediately starts the AP + portal.

        Args:
            on_pause:  called before the AP starts (e.g. pause your main app)
            on_resume: called after a successful connection (e.g. resume your main app)
        """
        self._on_pause = on_pause
        self._on_resume = on_resume
        self._button.start()
        logger.info("Setup Mode listener started (GPIO %d)", self.button_gpio)

        if self.auto_on_no_credentials and not self._connector.has_credentials():
            logger.info("No saved credentials found - starting setup AP automatically")
            threading.Thread(target=self._start_ap, daemon=True).start()
            self._result_event.wait()

    def run_blocking(self):
        """Start AP immediately and block until a network is configured."""
        self._start_ap()
        self._result_event.wait()

    def stop(self):
        """Stop the button listener."""
        self._button.stop()

    def _on_button_long_press(self):
        if self._active:
            return
        threading.Thread(target=self._start_ap, daemon=True).start()

    def _start_ap(self):
        self._active = True
        self._result_event.clear()

        if self._on_pause:
            try:
                self._on_pause()
            except Exception as e:
                logger.warning("on_pause callback error: %s", e)

        try:
            self._ap.start()
            self._web.start()
        except Exception as e:
            logger.error("Failed to start Setup Mode: %s", e)
            self._active = False
            self._result_event.set()

    def _on_connect_success(self):
        time.sleep(3)
        self._web.stop()
        self._ap.stop()
        self._active = False

        if self._on_resume:
            try:
                self._on_resume()
            except Exception as e:
                logger.warning("on_resume callback error: %s", e)

        self._result_event.set()

    def _on_connect_failure(self):
        time.sleep(2)
        subprocess.run(["sudo", "reboot"])
