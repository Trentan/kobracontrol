"""Kobra Control's start wizard (ui-foundation wizard.py): the steps as data and the plugin actions they run. Free
of the `orca` module; plugin.py wires it to the host, the service and the settings. Local network only.

Every text goes through tr(), so the guide is built in the plugin's language when it opens (spec())."""

import ipaddress

import locate
from i18n import tr

VERSION = 1   # a higher version opens the guide once more for those who finished or skipped this one


def spec():
    return {"id": "kobracontrol", "version": VERSION, "title": tr("Set up Kobra Control"), "steps": [
        {"id": "welcome", "kind": "info", "title": tr("Welcome"),
         "body": [tr("Kobra Control runs your Anycubic printer from OrcaSlicer over your local network: its status, "
                     "camera, ACE slots and files, and Print and Send from OrcaSlicer."),
                  tr("Turn on LAN mode on the printer first (Settings > Network > LAN mode). This takes a minute.")]},
        {"id": "find", "kind": "scan", "title": tr("Find your printer"),
         "body": tr("Printers in LAN mode on this network are listed. Pick yours, or type its address."),
         "action": "find_printers", "save": "use_printer",
         "manual": {"label": tr("Printer address"), "placeholder": "192.0.2.10"}},
        {"id": "test", "kind": "check", "title": tr("Connection"), "action": "check_printer", "optional": True,
         "body": tr("Kobra Control logs in to the printer and reads its status. Nothing on the printer changes.")},
        {"id": "send", "kind": "form", "title": tr("Print and Send"), "load": "bridge_values", "save": "save_bridge",
         "body": tr("OrcaSlicer's Print and Send reach the printer through Kobra Control's upload bridge. When you "
                    "select your Kobra printer preset, Kobra Control fills in its print host; save the preset then."),
         "fields": [{"key": "bridge", "kind": "switch", "label": tr("Accept Print and Send from OrcaSlicer")}]},
        {"id": "spools", "kind": "companions", "title": tr("Spools"), "ids": ["spooler"],
         "body": tr("Spooler shows your Spoolman spools and links them to the slots. To use Spoolman without it, "
                    "set its address in Settings > Spoolman.")},
        {"id": "done", "kind": "done", "title": tr("All set"),
         "body": tr("Open the Kobra Control tab to see your printer. You can change all of this later in Settings, "
                    "and open this guide again there or from Plugins > Run.")}]}


def _ok(text="", **data):
    return {"ok": True, "text": text, "data": data}


def _fail(text, **data):
    return {"ok": False, "text": text, "data": data}


def chosen_host(args):
    """The address use_printer saves: the picked item's, else the typed one; "" when it is not four numbers."""
    item = args.get("item") if isinstance(args.get("item"), dict) else {}
    host = str(item.get("id") or args.get("typed") or "").strip()
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return ""
    return host


def actions(store, search=None, check=None, on_saved=None):
    """{name: function(args) -> {"ok", "text", "data"}} for spec(). store: settings.Store; search() -> [(ip, headers)]
    (locate.search); check(host) -> [(label, ok, detail)]; on_saved(): the printer address changed."""
    search = search or locate.search

    def find_printers(args):
        found = search()
        items = [{"id": ip, "label": headers.get("SERVER") or tr("Anycubic printer"), "detail": ip}
                 for ip, headers in found]
        return _ok("" if items else tr("No printer answered. Check that LAN mode is on, or type its address."),
                   items=items)

    def use_printer(args):
        host = chosen_host(args)
        if not host:
            return _fail(tr("Type the printer's address as four numbers, like 192.168.1.50."))
        store.update({"host": host})
        if on_saved:
            on_saved()
        return _ok()

    def check_printer(args):
        host = store.effective().get("host") or ""
        if not host:
            return _fail(tr("No printer chosen yet."), rows=[{"label": tr("Printer"), "ok": False,
                                                                 "detail": tr("No printer chosen yet.")}])
        rows = [{"label": label, "ok": bool(ok), "detail": detail} for label, ok, detail in check(host)]
        return {"ok": all(r["ok"] for r in rows), "text": "", "data": {"rows": rows}}

    def bridge_values(args):
        return _ok(values={"bridge": bool(store.effective()["bridge_enabled"])})

    def save_bridge(args):
        values = args.get("values") if isinstance(args.get("values"), dict) else {}
        store.update({"bridge_enabled": values.get("bridge") is True})
        return _ok()

    return {"find_printers": find_printers, "use_printer": use_printer, "check_printer": check_printer,
            "bridge_values": bridge_values, "save_bridge": save_bridge}
