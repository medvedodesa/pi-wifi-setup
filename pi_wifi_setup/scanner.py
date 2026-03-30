import subprocess
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


class WiFiScanner:
    def __init__(self, interface: str = "wlan0"):
        self.interface = interface

    def scan(self) -> List[Dict]:
        """Scan for available WiFi networks using nmcli."""
        try:
            subprocess.run(
                ["nmcli", "dev", "wifi", "rescan"],
                capture_output=True, text=True, timeout=10
            )
            result = subprocess.run(
                ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY",
                 "dev", "wifi", "list"],
                capture_output=True, text=True, timeout=15
            )
            return self._parse_nmcli(result.stdout)
        except Exception as e:
            logger.error("Scan error: %s", e)
            return []

    def _parse_nmcli(self, output: str) -> List[Dict]:
        seen = {}
        for line in output.strip().splitlines():
            parts = line.split(":")
            if len(parts) < 3:
                continue
            ssid = parts[0].strip()
            if not ssid or ssid == "--":
                continue
            try:
                signal = int(parts[1].strip())
            except ValueError:
                signal = 0
            encrypted = parts[2].strip() not in ("", "--")

            if ssid not in seen or signal > seen[ssid]["signal"]:
                seen[ssid] = {
                    "ssid": ssid,
                    "signal": signal,
                    "encrypted": encrypted,
                    "channel": 0,
                }

        return sorted(seen.values(), key=lambda x: x["signal"], reverse=True)

    def signal_to_bars(self, signal_percent: int) -> int:
        """Convert signal percentage to bars (1-4)."""
        if signal_percent >= 75:
            return 4
        elif signal_percent >= 50:
            return 3
        elif signal_percent >= 25:
            return 2
        else:
            return 1
