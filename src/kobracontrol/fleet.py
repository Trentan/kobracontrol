"""The Printers tab: every saved printer (Settings > Printers) at once, LAN and Anycubic Cloud alike. Free of the
`orca` module.

Only saved printers are asked, and only while the page asks (it does every few seconds while the tab shows):
- a LAN printer through its own shared connection (service.connection), held open for the tab with a listener of its
  own and let go HOLD_S after the page's last ask, or at once when the tab hides. Letting go is service.release, so the
  printer in use, another listener and a print still tracked keep it open as before. A Kobra 3 or S1 takes one MQTT
  client: while the tab shows, the saved LAN printers are this plugin's.
- the cloud printers all from two account calls (the printer list and the job list), at most every CLOUD_EVERY s.
Pictures: a LAN printer's camera through one ffmpeg frame per SNAP_EVERY s, at most SNAP_WORKERS at a time; a cloud
printer has none without a live Agora join (the page offers its camera card instead), only its job's picture when the
cloud gives one on one of its hosts the plugin is allowed (cloud.IMAGE_HOSTS: the job pictures' S3 bucket). Nothing here moves or heats: act() pauses, resumes or stops.
"""

import base64
import threading
import time
import urllib.parse

import camera
import cloud
import kobra
from connection import camera_url_for
from i18n import lazy, tr

HOLD_S = 25.0          # as service.LEASE_SECONDS: the page asks every 5 s
SNAP_EVERY = 6.0
SNAP_WORKERS = 2
CLOUD_EVERY = 10.0
THUMB_HOSTS = cloud.IMAGE_HOSTS + (cloud.API_HOST,) + cloud.UPLOAD_HOSTS   # only the cloud hosts the plugin is allowed
THUMB_MAX = 512 * 1024
ACTIONS = ("pause", "resume", "stop")
SHOWN = ("printing", "paused", "busy")   # a file is shown only while it is the job
CLOUD_OFF = lazy("Anycubic Cloud is off: turn it on under Settings > Anycubic Cloud")
NOT_LISTED = lazy("that printer is not in Settings > Printers")


def _heater(temp, target):
    return {"temp": temp, "target": target} if isinstance(temp, (int, float)) else None


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _image(data):
    if data[:2] == b"\xff\xd8":
        return "data:image/jpeg;base64," + base64.b64encode(data).decode()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "data:image/png;base64," + base64.b64encode(data).decode()
    return None


def lan_card(row, view, error=""):
    """A LAN printer's card from its connection's view."""
    view = view or {}
    online = bool(view.get("connected"))
    state = (view.get("state") or "idle") if online else "offline"
    job = state in SHOWN
    return {**row, "cloud": False, "online": online, "error": "" if online else error, "state": state,
            "filename": (view.get("filename") or "") if job else "", "progress": _num(view.get("progress")) if job else None,
            "left": _num(view.get("remaining_s")) if job else None,
            "nozzle": _heater(view.get("nozzle_temp"), view.get("nozzle_target")) if online else None,
            "bed": _heater(view.get("bed_temp"), view.get("bed_target")) if online else None, "image": None}


def cloud_card(row, entry, project, error=""):
    """A cloud printer's card from the account's printer list entry and its active job (cloud.info_report's fields;
    remain_time in minutes, checked on a live printer)."""
    card = {**row, "cloud": True, "online": False, "error": error, "state": "offline", "filename": "", "progress": None,
            "left": None, "nozzle": None, "bed": None, "image": None}
    if entry is None:
        card["error"] = error or tr(cloud.NOT_ON_ACCOUNT) % cloud.printer_id(row["host"])
        return card
    if cloud._int(entry.get("device_status")) != 1:
        card["error"] = tr(cloud.OFFLINE) % (entry.get("name") or row["name"])
        return card
    temps = cloud._obj(entry.get("parameter"))
    card.update(online=True, error="", state="idle", nozzle=_heater(temps.get("curr_nozzle_temp"), temps.get("target_nozzle_temp")),
                bed=_heater(temps.get("curr_hotbed_temp"), temps.get("target_hotbed_temp")))
    if project:
        printing = cloud._int(project.get("print_status")) == cloud.PRINTING
        remain = cloud._int(project.get("remain_time"))
        card.update(state="paused" if cloud._int(project.get("pause")) else "printing" if printing else "busy",
                    filename=str(project.get("gcode_name") or project.get("name") or ""),
                    progress=cloud._int(project.get("progress")), left=remain * 60 if remain is not None else None)
    return card


class Fleet:
    def __init__(self, svc, log=print, snapshot=camera.snapshot, https=cloud.https, clock=time.monotonic):
        self.svc, self.log, self.snapshot, self.https, self.clock = svc, log, snapshot, https, clock
        self.lock = threading.Lock()
        self._held = {}          # host -> the Connection this tab holds open (our listener on it)
        self._until = 0.0
        self._reaper = None
        self._images = {}        # host -> (when, data URL or None)
        self._grabbing = set()
        self._slots = threading.BoundedSemaphore(SNAP_WORKERS)
        self._capture = {}       # host -> (camera_url_rev, printer object): startCapture sent for it
        self._refused = set()    # camera URLs not on their printer, logged once
        self._cloud = (-CLOUD_EVERY, {}, {}, "")   # (when, entries by id, jobs by printer id, error)
        self._thumbs = {}        # job picture URL -> data URL or None

    @staticmethod
    def _keep(conn):   # our listener: the connection stays while it is there
        pass

    # ------------------------------------------------------------------ the page's ask
    def summary(self, rows, camera_on=True):
        """rows: plugin.printer_summaries() ({id, name, host, active}) -> one card each, in that order."""
        rows = [{k: r[k] for k in ("id", "name", "host", "active")} for r in rows]
        lan = [r["host"] for r in rows if r["host"] and not cloud.printer_id(r["host"])]
        self._hold(lan)
        clouded = any(cloud.printer_id(r["host"]) for r in rows)
        _, entries, jobs, error = self._cloud_status() if clouded else (0, {}, {}, "")
        cards = []
        for r in rows:
            pid = cloud.printer_id(r["host"])
            if pid:
                card = cloud_card(r, entries.get(pid), jobs.get(pid), error)
                if camera_on:
                    card["image"] = self._thumb(jobs.get(pid)) if card["online"] else None
            else:
                conn = self._held.get(r["host"])
                card = lan_card(r, conn.view() if conn else None, (conn.error if conn else "") or tr("the printer is not connected"))
                if camera_on and card["online"]:
                    card["image"] = self._picture(r["host"], conn)
            cards.append(card)
        return cards

    # ------------------------------------------------------------------ LAN connections held for the tab
    def _hold(self, hosts):
        with self.lock:
            self._until = self.clock() + HOLD_S
            gone = [h for h in self._held if h not in hosts]
        for h in gone:
            self._let_go(h)
        for h in hosts:
            if h in self._held:
                continue
            try:
                conn = self.svc.connection(h)
            except kobra.KobraError as e:
                self.log("kobracontrol fleet: %s not connected (%s)" % (h, e))
                continue
            conn.add_listener(self._keep)
            with self.lock:
                self._held[h] = conn
        with self.lock:
            if self._held and (self._reaper is None or not self._reaper.is_alive()):
                self._reaper = threading.Thread(target=self._reap, name="kobracontrol-fleet", daemon=True)
                self._reaper.start()

    def _reap(self):
        while True:
            time.sleep(1.0)
            with self.lock:
                done = self.clock() >= self._until or not self._held
            if done:
                self.let_go()
                return

    def _let_go(self, host):
        with self.lock:
            conn = self._held.pop(host, None)
            self._images.pop(host, None)
            self._capture.pop(host, None)
        if conn is not None:
            conn.remove_listener(self._keep)
            self.svc.release(host)

    def let_go(self):
        """The tab hid (or nobody asked for HOLD_S): every LAN connection it held is released."""
        for h in list(self._held):
            self._let_go(h)

    # ------------------------------------------------------------------ pictures
    def _picture(self, host, conn):
        with self.lock:
            at, image = self._images.get(host, (None, None))
            due = (at is None or self.clock() - at >= SNAP_EVERY) and host not in self._grabbing
            if due:
                self._grabbing.add(host)
        if due:
            threading.Thread(target=self._grab, args=(host, conn), name="kobracontrol-fleet-cam", daemon=True).start()
        return image

    def _grab(self, host, conn):
        image = None
        try:
            with self._slots:   # at most SNAP_WORKERS ffmpeg at once
                image = self._frame(host, conn)
        except Exception as e:   # one printer's camera never stops the others
            self.log("kobracontrol fleet: %s camera picture not taken (%r)" % (host, e))
        finally:
            with self.lock:
                if host in self._held:
                    self._images[host] = (self.clock(), image)
                self._grabbing.discard(host)

    def _frame(self, host, conn):
        printer, view = conn.printer, conn.view()
        if printer is None or not view.get("connected"):
            return None
        key = (view.get("camera_url_rev"), id(printer))
        if self._capture.get(host) != key:   # the stream runs once the printer is asked to (as service._camera_tick)
            self._capture[host] = key
            printer.start_camera()
            view = conn.view()
        url = camera_url_for(view, host, self.log, self._refused)
        target = self.svc.target
        exe = camera.find_ffmpeg(self.svc.requirements.ffmpeg() or (target.ffmpeg_path if target else ""))
        if not url or exe is None:
            return None
        jpeg = self.snapshot(url, exe)
        return _image(jpeg) if jpeg else None

    def _thumb(self, project):
        """The cloud job's picture as a data URL, fetched once per URL on its own thread; only from THUMB_HOSTS."""
        url = str((project or {}).get("img") or "")
        if not url:
            return None
        with self.lock:
            if url in self._thumbs:
                return self._thumbs[url]
            self._thumbs[url] = None   # asked once: a failure stays without a picture
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in THUMB_HOSTS:
            return None
        threading.Thread(target=self._fetch_thumb, args=(url, parts), name="kobracontrol-fleet-thumb", daemon=True).start()
        return None

    def _fetch_thumb(self, url, parts):
        try:
            status, data = self.https("GET", parts.hostname, parts.path + ("?" + parts.query if parts.query else ""), {}, None, 10)
            image = _image(data) if status == 200 and len(data) <= THUMB_MAX else None
        except (kobra.KobraError, OSError) as e:
            self.log("kobracontrol fleet: job picture not read (%s)" % e)
            image = None
        with self.lock:
            self._thumbs[url] = image

    # ------------------------------------------------------------------ Anycubic Cloud
    def _cloud_status(self):
        with self.lock:
            if self.clock() - self._cloud[0] < CLOUD_EVERY:
                return self._cloud
        account = self.svc.cloud
        if account is None:
            got = (self.clock(), {}, {}, tr(CLOUD_OFF))
        else:
            try:
                entries = {str(p.get("id")): p for p in account.printers()}
                got = (self.clock(), entries, account.active_projects(), "")
            except kobra.KobraError as e:
                self.log("kobracontrol fleet: Anycubic Cloud status not read (%s)" % e)
                got = (self.clock(), {}, {}, str(e))
        with self.lock:
            self._cloud = got
        return got

    # ------------------------------------------------------------------ Pause, Resume, Stop
    def act(self, rows, printer_id, action):
        """Pause, resume or stop the job of the saved printer `printer_id` (one of rows). -> {"id", "action"}."""
        if action not in ACTIONS:
            raise ValueError(tr("unknown command %s") % action)
        row = next((r for r in rows if r["id"] == printer_id), None)
        if row is None:
            raise ValueError(tr(NOT_LISTED))
        pid = cloud.printer_id(row["host"])
        if pid:   # the account's order, re-read right before (cloud.Account.control): no MQTT session for it
            if self.svc.cloud is None:
                raise kobra.KobraError(tr(CLOUD_OFF))
            self.svc.cloud.control(pid, action)
            with self.lock:
                self._cloud = (-CLOUD_EVERY, {}, {}, "")   # the next ask reads the cloud again
        else:   # the Dashboard's command on that printer's connection: its state checked first (service._allowed)
            self.svc.call(row["host"], action)
        return {"id": printer_id, "action": action}
