"""
pi_wifi_setup - WiFi configuration portal for Raspberry Pi.
Triggered by a physical button press or automatically when no credentials are saved.
Creates a captive portal access point with a web UI for network selection.
"""

from .setup_mode import SetupMode
from .wifi_connector import WiFiConnector

__version__ = "1.0.0"
__author__ = "Mikhail Shmarov"
__email__ = "inno.menu.ar@gmail.com"
__all__ = ["SetupMode", "WiFiConnector"]
