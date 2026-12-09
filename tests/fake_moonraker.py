"""FakeMoonraker: a local fake of a Rinkhals printer's Moonraker (HTTP on a random 127.0.0.1 port) for tests. It also
answers Anycubic's /info the way a printer with LAN mode off does (ctrlType "cloud"), so one port can stand for the
printer's LAN port and its Moonraker.

    with FakeMoonraker() as fake:
        fake.status["extruder"] = {"temperature": 200, "target": 210}
        ...

Shapes follow Rinkhals' Moonraker (the repository's 4-apps folder, rinkhals/apps/40-moonraker): /server/info lists the "kobra" and
"mmu_ace" components and the not-in-LAN-mode warning (kobra.py:234); /server/mmu-ace answers {"status": {"mmu",
"mmu_machine"}} (mmu_ace.py:1428, 2433). Every answer is wrapped in {"result": ...} as Moonraker does.
Knobs: `gcode_store`, `respond` and `fail_script` (the G-code console), `components`, `warnings`, `status` (objects by name), `mmu` (the /server/mmu-ace result or None for 404),
`devices` (power devices), `files` (the gcodes root listing), `anycubic_info` (dict served at /info).
Recorded: `requests` (list of {"method", "path", "query" (dict of first values), "body" (bytes), "headers"}).
"""

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LAN_WARNING = "Your Kobra printer is not in LAN mode, prints won't be shown on the printer screen"


class FakeMoonraker:
    def __init__(self):
        self.host = "127.0.0.1"
        self.components = ["kobra", "mmu_ace", "power", "file_manager"]
        self.warnings = [LAN_WARNING]
        self.status = {"extruder": {"temperature": 24.5, "target": 0}, "heater_bed": {"temperature": 23.0, "target": 0},
                       "print_stats": {"state": "standby", "filename": "", "print_duration": 0, "info": {}},
                       "virtual_sdcard": {"progress": 0}, "fan": {"speed": 0}, "toolhead": {}, "gcode_move": {}}
        self.mmu = None
        self.devices = [{"device": "chamber_light", "status": "on", "type": "shell"}]
        self.files = []
        self.gcode_store = []      # /server/gcode_store entries {"message", "time", "type"}
        self.respond = {}          # script -> the response lines a sent script adds to gcode_store
        self.fail_script = ""      # a sent script answers HTTP 400 with this message, as Klipper's errors do
        self.anycubic_info = {"ctrlType": "cloud", "modelId": "20025", "modelName": "Anycubic Kobra S1"}
        self.requests = []
        self._server = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    @property
    def port(self):
        return self._server.server_address[1]

    def start(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self, code, result):
                body = json.dumps({"result": result} if code < 300 else {"error": {"code": code, "message": result}})
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body.encode())

            def _handle(self, method):
                url = urllib.parse.urlsplit(self.path)
                query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size) if size else b""
                fake.requests.append({"method": method, "path": url.path, "query": query, "body": body,
                                      "headers": dict(self.headers)})
                code, result = fake.route(method, url.path, query)
                if url.path == "/info" and code == 200:   # Anycubic's own /info: not wrapped
                    body = json.dumps(result).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self._answer(code, result)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_DELETE(self):
                self._handle("DELETE")

        self._server = ThreadingHTTPServer((self.host, 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()

    def route(self, method, path, query):
        if path == "/info":
            return 200, self.anycubic_info
        if path == "/server/info":
            return 200, {"klippy_state": "ready", "components": list(self.components), "warnings": list(self.warnings),
                         "moonraker_version": "v0.9.3"}
        if path == "/printer/objects/query":
            return 200, {"eventtime": 1.0, "status": {k: self.status.get(k, {}) for k in query}}
        if path == "/server/mmu-ace":
            return (200, self.mmu) if self.mmu is not None else (404, "Not Found")
        if path == "/machine/device_power/devices":
            return 200, {"devices": list(self.devices)}
        if path == "/machine/device_power/device":
            return 200, {query.get("device", ""): query.get("action", "")}
        if path == "/server/gcode_store":
            return 200, {"gcode_store": self.gcode_store[-int(query.get("count") or 100):]}
        if method == "POST" and path == "/printer/gcode/script":
            if self.fail_script:
                return 400, self.fail_script
            at = (self.gcode_store[-1]["time"] if self.gcode_store else 0.0) + 1
            for i, line in enumerate(query.get("script", "").split("\n")):
                self.gcode_store.append({"message": line, "time": at + i, "type": "command"})
                self.gcode_store += [{"message": m, "time": at + i + 0.5, "type": "response"} for m in self.respond.get(line, ())]
            return 200, "ok"
        if path == "/server/files/list":
            return 200, list(self.files)
        if path.startswith("/server/files/gcodes/") and method == "DELETE":
            return 200, {"item": {"path": path.split("/server/files/gcodes/", 1)[1], "root": "gcodes"}, "action": "delete_file"}
        if path == "/server/files/upload":
            return 201, {"item": {"path": "x", "root": "gcodes"}, "action": "create_file"}
        if method == "POST" and path in ("/printer/print/start", "/printer/print/pause", "/printer/print/resume",
                                         "/printer/print/cancel", "/printer/gcode/script",
                                         "/server/filament_hub/start_drying", "/server/filament_hub/stop_drying"):
            return 200, "ok"
        return 404, "Not Found"

    def calls(self, method, path):
        return [r for r in self.requests if r["method"] == method and r["path"] == path]

    def scripts(self):
        return [r["query"].get("script", "") for r in self.calls("POST", "/printer/gcode/script")]
