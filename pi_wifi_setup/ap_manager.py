import os
import subprocess
import tempfile
import time
import logging

logger = logging.getLogger(__name__)

AP_IP = "192.168.4.1"
DHCP_RANGE = "192.168.4.2,192.168.4.20,12h"

HOSTAPD_CONF_TEMPLATE = """
interface=uap0
{driver_line}
ssid={ssid}
hw_mode=g
channel=6
wmm_enabled=0
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
{auth_block}
"""

HOSTAPD_CONF_WPA = """
wpa=2
wpa_passphrase={password}
wpa_key_mgmt=WPA-PSK
wpa_pairwise=TKIP
rsn_pairwise=CCMP
"""

DNSMASQ_CONF_TEMPLATE = """
interface=uap0
bind-dynamic
domain-needed
bogus-priv
dhcp-range={dhcp_range}
dhcp-option=3,{ap_ip}
dhcp-option=6,{ap_ip}
address=/#/{ap_ip}
no-resolv
"""


class APManager:
    def __init__(self, ssid: str = "VendingSetup", password: str = None):
        self.ssid = ssid
        self.password = password
        self._hostapd_proc = None
        self._dnsmasq_proc = None
        self._hostapd_conf_path = None
        self._dnsmasq_conf_path = None

    def start(self):
        try:
            self._create_virtual_interface()
            self._configure_interface()
            self._start_hostapd()
            self._start_dnsmasq()
            self._setup_iptables()
        except Exception as e:
            logger.error("AP startup error: %s", e)
            self.stop()
            raise

    def stop(self):
        self._teardown_iptables()
        self._stop_process(self._dnsmasq_proc, "dnsmasq")
        self._stop_process(self._hostapd_proc, "hostapd")
        self._remove_virtual_interface()
        self._cleanup_temp_files()

    @property
    def is_running(self) -> bool:
        return self._hostapd_proc is not None and self._hostapd_proc.poll() is None

    def _run(self, cmd: list, check: bool = True, **kwargs):
        return subprocess.run(cmd, check=check, capture_output=True, text=True, **kwargs)

    def _create_virtual_interface(self):
        self._run(["iw", "dev", "uap0", "del"], check=False)
        time.sleep(0.5)
        self._run(["iw", "dev", "wlan0", "interface", "add", "uap0", "type", "__ap"])

    def _configure_interface(self):
        self._run(["ip", "link", "set", "uap0", "up"])
        self._run(["ip", "addr", "flush", "dev", "uap0"], check=False)
        self._run(["ip", "addr", "add", f"{AP_IP}/24", "dev", "uap0"])
        time.sleep(0.5)

    def _build_hostapd_conf(self, with_driver: bool = True) -> str:
        auth_block = HOSTAPD_CONF_WPA.format(password=self.password) if self.password else ""
        driver_line = "driver=nl80211" if with_driver else ""
        return HOSTAPD_CONF_TEMPLATE.format(
            ssid=self.ssid,
            auth_block=auth_block,
            driver_line=driver_line,
        )

    def _write_hostapd_conf(self, content: str) -> str:
        if self._hostapd_conf_path and os.path.exists(self._hostapd_conf_path):
            os.unlink(self._hostapd_conf_path)
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False, prefix="hostapd_")
        tmp.write(content)
        tmp.flush()
        tmp.close()
        self._hostapd_conf_path = tmp.name
        return tmp.name

    def _launch_hostapd(self, conf_path: str) -> subprocess.Popen:
        proc = subprocess.Popen(
            ["hostapd", conf_path],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        time.sleep(2)
        return proc

    def _start_hostapd(self):
        conf_path = self._write_hostapd_conf(self._build_hostapd_conf(with_driver=True))
        proc = self._launch_hostapd(conf_path)

        if proc.poll() is not None:
            stderr = proc.stderr.read().decode()
            logger.warning("hostapd failed with driver=nl80211, retrying without driver line: %s", stderr)

            conf_path = self._write_hostapd_conf(self._build_hostapd_conf(with_driver=False))
            proc = self._launch_hostapd(conf_path)

            if proc.poll() is not None:
                stderr = proc.stderr.read().decode()
                raise RuntimeError(f"hostapd exited immediately: {stderr}")

        self._hostapd_proc = proc

    def _start_dnsmasq(self):
        self._run(["ip", "addr", "flush", "dev", "uap0"], check=False)
        self._run(["ip", "addr", "add", f"{AP_IP}/24", "dev", "uap0"], check=False)
        time.sleep(0.5)

        conf_content = DNSMASQ_CONF_TEMPLATE.format(dhcp_range=DHCP_RANGE, ap_ip=AP_IP)
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False, prefix="dnsmasq_")
        tmp.write(conf_content)
        tmp.flush()
        self._dnsmasq_conf_path = tmp.name
        tmp.close()

        self._run(["systemctl", "stop", "dnsmasq"], check=False)

        self._dnsmasq_proc = subprocess.Popen(
            ["dnsmasq", "--no-daemon", f"--conf-file={self._dnsmasq_conf_path}"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        time.sleep(1)

        if self._dnsmasq_proc.poll() is not None:
            stderr = self._dnsmasq_proc.stderr.read().decode()
            raise RuntimeError(f"dnsmasq exited immediately: {stderr}")

    def _setup_iptables(self):
        rules = [
            ["/usr/sbin/iptables", "-t", "nat", "-A", "POSTROUTING", "-o", "wlan0", "-j", "MASQUERADE"],
            ["/usr/sbin/iptables", "-t", "nat", "-A", "PREROUTING", "-i", "uap0",
             "-p", "tcp", "--dport", "80", "-j", "REDIRECT", "--to-port", "80"],
            ["/usr/sbin/iptables", "-t", "nat", "-A", "PREROUTING", "-i", "uap0",
             "-p", "tcp", "--dport", "443", "-j", "REDIRECT", "--to-port", "80"],
        ]
        for rule in rules:
            self._run(rule, check=False)
        with open("/proc/sys/net/ipv4/ip_forward", "w") as f:
            f.write("1")

    def _teardown_iptables(self):
        rules = [
            ["/usr/sbin/iptables", "-t", "nat", "-D", "POSTROUTING", "-o", "wlan0", "-j", "MASQUERADE"],
            ["/usr/sbin/iptables", "-t", "nat", "-D", "PREROUTING", "-i", "uap0",
             "-p", "tcp", "--dport", "80", "-j", "REDIRECT", "--to-port", "80"],
            ["/usr/sbin/iptables", "-t", "nat", "-D", "PREROUTING", "-i", "uap0",
             "-p", "tcp", "--dport", "443", "-j", "REDIRECT", "--to-port", "80"],
        ]
        for rule in rules:
            self._run(rule, check=False)

    def _stop_process(self, proc, name: str):
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _remove_virtual_interface(self):
        self._run(["iw", "dev", "uap0", "del"], check=False)

    def _cleanup_temp_files(self):
        for path in [self._hostapd_conf_path, self._dnsmasq_conf_path]:
            if path and os.path.exists(path):
                os.unlink(path)
