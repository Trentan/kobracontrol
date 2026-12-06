"""The spool holder's material and colour on a printer that keeps none: a Kobra 3, S1 or 4 without an ACE reports no
box at all, so its holder is a slot Kobra Control makes up (ace.aggregate_slots) and multiColorBox/setInfo has no box
to write to (box -1 there is refused). What the user sets is kept here instead, per printer serial (the MQTT
device id), in holder.json in the plugin's storage folder: {"v": 1, "printers": {serial: {"type", "color"}}}.

  Holders(path)          path "" or None: kept in memory only
  .get(serial)           {"type": str, "color": [r, g, b]} or None
  .set(serial, type, color)
  own_holder(boxes, mode)  True when the holder slot is Kobra Control's own (no head box -1 reported)
  overlay(slots, held)   the slots with the kept material on the own holder slot"""

import os
import threading

import filelock
import peers

MAX_PRINTERS = 64   # ponytail: oldest dropped past this; a person has a handful of printers


def own_holder(boxes, mode):
    return mode == "toolhead" and not any(isinstance(b, dict) and b.get("id") == -1 for b in boxes or ())


def overlay(slots, held):
    if not held:
        return slots
    return [{**s, "type": held["type"], "color": list(held["color"])} if s.get("box_id") == -1 and s.get("index") == 0
            else s for s in slots]


def _valid(entry):
    if not isinstance(entry, dict) or not isinstance(entry.get("type"), str) or not entry["type"]:
        return None
    color = entry.get("color")
    if not (isinstance(color, list) and len(color) == 3 and all(isinstance(c, int) and 0 <= c <= 255 for c in color)):
        return None
    return {"type": entry["type"][:20], "color": list(color)}


def _stamp(path):
    try:
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


class Holders:
    """Several OrcaSlicer windows share holder.json: a save takes its lock, re-reads it, changes one printer and
    replaces it; a read re-reads it when another window changed it."""

    def __init__(self, path=None, log=print):
        self.path, self.log, self._lock, self._data, self._stamp = path or "", log, threading.Lock(), None, None

    def _load(self, force=False):   # caller holds the lock
        stamp = _stamp(self.path) if self.path else None
        if self._data is None or force or (stamp is not None and stamp != self._stamp):
            doc, problem = peers.read_json(self.path)
            if problem and problem != "missing":
                self.log("spool holder materials not read (%s); starting empty" % problem)
            raw = (doc or {}).get("printers")
            fresh = {k: v for k, v in ((str(k), _valid(v)) for k, v in (raw or {}).items()) if v} \
                if isinstance(raw, dict) else {}
            self._data = fresh if doc is not None or self._data is None else self._data   # file gone: keep the session's
            self._stamp = stamp
        return self._data

    def get(self, serial):
        if not serial:
            return None
        with self._lock:
            held = self._load().get(str(serial))
            return dict(held, color=list(held["color"])) if held else None

    def _put(self, data, serial, entry):
        data = {k: v for k, v in data.items() if k != serial}
        data[serial] = entry
        return dict(list(data.items())[-MAX_PRINTERS:])

    def set(self, serial, type_, color):
        """Keep it; OSError when holder.json can't be locked or written (the material is still kept for this
        session)."""
        if not serial:
            raise ValueError("no printer serial")
        entry = _valid({"type": type_, "color": list(color)})
        if entry is None:
            raise ValueError("bad material or colour")
        serial = str(serial)
        with self._lock:
            if not self.path:
                self._data = self._put(self._load(), serial, entry)
                return
            try:
                with filelock.locked(self.path):
                    data = self._put(self._load(force=True), serial, entry)
                    peers.write_json(self.path, {"v": 1, "printers": data})
                    self._data, self._stamp = data, _stamp(self.path)
            except OSError:
                self._data = self._put(self._data or {}, serial, entry)
                raise
