import subprocess
import time
import logging

logger = logging.getLogger(__name__)


class WiFiConnector:
    def __init__(self, interface: str = "wlan0"):
        self.interface = interface

    def has_credentials(self) -> bool:
        """Check whether any WiFi connections are saved in NetworkManager."""
        result = subprocess.run(
            ["nmcli", "-t", "-f", "TYPE,STATE", "connection", "show", "--active"],
            capture_output=True, text=True
        )
        return "wifi" in result.stdout

    def connect(self, ssid: str, password: str, timeout: int = 30) -> bool:
        """Connect to a WiFi network via nmcli and persist credentials."""
        result = subprocess.run(
            ["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"],
            capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            parts = line.split(":")
            if len(parts) >= 2 and parts[1] == "802-11-wireless":
                subprocess.run(
                    ["nmcli", "connection", "delete", parts[0]],
                    capture_output=True, text=True
                )

        if password:
            result = subprocess.run(
                ["nmcli", "connection", "add",
                 "type", "wifi",
                 "ssid", ssid,
                 "wifi-sec.key-mgmt", "wpa-psk",
                 "wifi-sec.psk", password,
                 "connection.autoconnect", "yes",
                 "connection.id", ssid,
                 "ifname", self.interface],
                capture_output=True, text=True
            )
        else:
            result = subprocess.run(
                ["nmcli", "connection", "add",
                 "type", "wifi",
                 "ssid", ssid,
                 "connection.autoconnect", "yes",
                 "connection.id", ssid,
                 "ifname", self.interface],
                capture_output=True, text=True
            )

        logger.info("nmcli add: %s", result.stdout.strip())

        subprocess.run(
            ["nmcli", "connection", "up", "id", ssid],
            capture_output=True, text=True
        )

        start = time.time()
        while time.time() - start < timeout:
            status = self.get_status()
            if status.get("connected") and status.get("ssid") == ssid:
                return True
            time.sleep(2)

        logger.warning("Connection timed out for '%s'", ssid)
        return False

    def get_status(self) -> dict:
        """Get current WiFi connection status."""
        result = subprocess.run(
            ["nmcli", "-t", "-f", "DEVICE,STATE,CONNECTION",
             "device", "status"],
            capture_output=True, text=True
        )
        for line in result.stdout.strip().splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[0] == self.interface:
                connected = parts[1] == "connected"
                ssid = parts[2] if connected else ""
                ip = self._get_ip() if connected else ""
                return {
                    "connected": connected,
                    "ssid": ssid,
                    "ip_address": ip,
                    "wpa_state": "COMPLETED" if connected else "DISCONNECTED",
                }
        return {"connected": False, "wpa_state": "DISCONNECTED"}

    def _get_ip(self) -> str:
        result = subprocess.run(
            ["ip", "-4", "addr", "show", self.interface],
            capture_output=True, text=True
        )
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.startswith("inet "):
                return line.split()[1].split("/")[0]
        return ""
