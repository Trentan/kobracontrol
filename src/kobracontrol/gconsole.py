"""The G-code console (Settings > General > G-code console, off by default): which typed lines may go to a printer.

Only Rinkhals' Moonraker takes raw G-code (POST /printer/gcode/script); Anycubic's LAN mode and Anycubic Cloud have no
G-code channel (docs/protocol.md; KX-Bridge and Kobralink map a handful of Moonraker scripts to their own commands and
drop the rest), so the service offers the console through Rinkhals only. There, a line goes only when its command is
on ALLOWED: moves, the fan, motors off and status reads. Heating is refused with its own reason, whatever the heating
flags say: the console is not a way around them. A macro or any other command is refused too, as what it runs (heating
included) can't be checked from here.

A line's command is found the way Klipper finds it (klippy/gcode.py _process_commands: upper case, `;` comment cut,
split on `([A-Z_]+|[A-Z*/])`, an `N` line number skipped), so case, spacing, line numbers and checksums can't change
which command runs. Anycubic's GoKlipper may parse differently, so heating is also looked for in the whole line with
its spacing removed, past a `#` too: a heating code anywhere in a line refuses the script."""

import re

from i18n import lazy, tr

MAX_LINES = 20
MAX_LINE = 200
ALLOWED = frozenset((
    "G0", "G1", "G4", "G28", "G90", "G91", "G92", "M82", "M83", "M18", "M84",   # moves, waits, positions, motors off
    "M106", "M107", "M220", "M221",                                            # part fan, speed and flow factors
    "M105", "M114", "M115", "M117", "M118", "M400",                            # reports, messages, wait for moves
    "GET_POSITION", "QUERY_ENDSTOPS", "QUERY_PROBE", "STATUS", "HELP",
))
_ARGS = re.compile(r"([A-Z_]+|[A-Z*/])")   # Klipper's args_r
# Heating, spacing removed: Marlin/Klipper nozzle, bed and chamber targets and waits (M104 M109 M140 M190 M141 M191),
# PID tuning (M303), RepRapFirmware's M568 and wait-for-temperatures M116, and Klipper's heater commands.
_HEAT = re.compile(r"M(?:10[49]|14[01]|19[01]|303|568|116)(?!\d)|HEATER|TEMPERATURE|PID_CALIBRATE")
_PRINTABLE = re.compile(r"[\x20-\x7e\t]*")

EMPTY = lazy("the script is empty; nothing was sent")
TOO_MANY = lazy("the console sends at most %d lines at once; nothing was sent")
TOO_LONG = lazy("line %d is too long (at most %d characters); nothing was sent")
BAD_CHAR = lazy("line %d has a character the console doesn't send (letters, digits and plain punctuation only); "
                "nothing was sent")
HEATING = lazy("line %d heats the printer: the console never sends heating commands; set temperatures with the "
               "Dashboard's controls. Nothing was sent")
NOT_ALLOWED = lazy("line %d runs %s: the console sends only moves, the fan, motors off and status commands, as what "
                   "a macro or another command does can't be checked here. Nothing was sent")


def command(line):
    """The command Klipper runs for one line ("" for none): klippy/gcode.py _process_commands."""
    text = line.strip().split(";", 1)[0].upper()
    parts = _ARGS.split(text)
    if len(parts) >= 3 and parts[1] != "N":
        return parts[1] + parts[2].strip()
    if len(parts) >= 5 and parts[1] == "N":
        return parts[3] + parts[4].strip()
    return ""


def check(script):
    """The lines to send, comments and blank lines left out; ValueError (in the page's language) says why not."""
    lines = re.split(r"\r\n|\r|\n", script) if isinstance(script, str) else []
    if len(lines) > MAX_LINES:
        raise ValueError(tr(TOO_MANY) % MAX_LINES)
    out = []
    for n, raw in enumerate(lines, 1):
        if len(raw) > MAX_LINE:
            raise ValueError(tr(TOO_LONG) % (n, MAX_LINE))
        if not _PRINTABLE.fullmatch(raw):
            raise ValueError(tr(BAD_CHAR) % n)
        if _HEAT.search(re.sub(r"\s+", "", raw.upper())):
            raise ValueError(tr(HEATING) % n)
        text, cmd = raw.split(";", 1)[0].strip(), command(raw)
        if not text:
            continue
        if cmd not in ALLOWED:
            raise ValueError(tr(NOT_ALLOWED) % (n, cmd or text))
        out.append(text)
    if not out:
        raise ValueError(tr(EMPTY))
    return out
