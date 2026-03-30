import threading
import logging
from pathlib import Path
from flask import Flask, request, jsonify, render_template, redirect
from typing import Callable

logger = logging.getLogger(__name__)

CAPTIVE_PORTAL_PROBES = [
    "/generate_204", "/gen_204", "/connectivitycheck", "/connectivity-check",
    "/hotspot-detect.html", "/library/test/success.html", "/success.txt", "/bag",
    "/ncsi.txt", "/redirect", "/portal",
]

TEMPLATES_DIR = Path(__file__).parent / "templates"


class WebServer:
    def __init__(self, scanner, connector, on_success: Callable, on_failure: Callable):
        self.scanner = scanner
        self.connector = connector
        self.on_success = on_success
        self.on_failure = on_failure
        self.app = Flask(__name__, template_folder=str(TEMPLATES_DIR))
        self._setup_routes()

    def start(self, host: str = "0.0.0.0", port: int = 80):
        threading.Thread(
            target=lambda: self.app.run(host=host, port=port, debug=False, use_reloader=False),
            daemon=True
        ).start()

    def stop(self):
        pass

    def _setup_routes(self):
        app = self.app

        for probe_path in CAPTIVE_PORTAL_PROBES:
            app.add_url_rule(
                probe_path,
                endpoint=f"probe_{probe_path.replace('/', '_')}",
                view_func=self._captive_redirect
            )

        @app.route("/", methods=["GET"])
        def index():
            return render_template("index.html", error=None, success=None)

        @app.route("/scan", methods=["GET"])
        def scan():
            networks = self.scanner.scan()
            for net in networks:
                net["bars"] = self.scanner.signal_to_bars(net["signal"])
            return jsonify(networks)

        @app.route("/connect", methods=["POST"])
        def connect():
            ssid = request.form.get("ssid", "").strip()
            password = request.form.get("password", "").strip()
            if not ssid:
                return render_template("index.html", error="Please specify an SSID", success=None)
            threading.Thread(
                target=self._attempt_connect, args=(ssid, password), daemon=True
            ).start()
            return render_template("index.html", connecting=True, ssid=ssid, error=None, success=None)

        @app.route("/status", methods=["GET"])
        def status():
            wpa_status = self.connector.get_status()
            connected = wpa_status.get("wpa_state") == "COMPLETED"
            return jsonify({
                "connected": connected,
                "ip": wpa_status.get("ip_address", ""),
                "ssid": wpa_status.get("ssid", ""),
            })

        @app.route("/<path:path>", methods=["GET", "POST"])
        def catch_all(path):
            return redirect("/")

    def _captive_redirect(self):
        if request.path in ("/generate_204", "/gen_204"):
            return "", 302, {"Location": "http://192.168.4.1/"}
        return redirect("http://192.168.4.1/")

    def _attempt_connect(self, ssid: str, password: str):
        success = self.connector.connect(ssid, password, timeout=20)
        if success:
            self.on_success()
        else:
            self.on_failure()
