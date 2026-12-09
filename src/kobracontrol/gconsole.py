"""The G-code console (Settings > General > G-code console, off by default): which typed lines may go to a printer.

Only Rinkhals' Moonraker takes raw G-code (POST /printer/gcode/script); Anycubic's LAN mode and Anycubic Cloud have no
G-code channel (docs/protocol.md; KX-Bridge and Kobralink map a handful of Moonraker scripts to their own commands and
drop the rest), so the service offers the console through Rinkhals only. There, a line goes only when it is one of
ALLOWED, written in a strict form: moves, the part fan, motors off and status reads. Heating is refused with its own
reason, whatever the heating flags say: the console is not a way around them. A macro or any other command is refused
too, as what it runs (heating included) can't be checked from here.

Strict form, so no parser (Klipper's or Anycubic's GoKlipper) can read a second command out of a line: an optional `N`
line number, one command, then for a G/M code only parameter words whose letter is not G, M, N or T, each a letter and maybe a
number, ending at a space, a `*` or the end of the line (so `G1 PAUSE` or `X-1E5` is not read as parameters), an optional `*` checksum, an optional `;` comment. The extended commands take no parameters. Heating is also
looked for in the whole line with its spacing removed, comment included, so a parser that reads past `;` or `#` still
finds nothing to heat with. Left out on purpose: G4 (a long dwell stalls every later command), M220/M221 (they carry
into the next print), M117/M118 (free text), and the probe and macros.
"""

import re

from i18n import lazy, tr

MAX_LINES = 20
MAX_LINE = 200
CODES = frozenset((
    "G0", "G1", "G28", "G90", "G91", "G92", "M82", "M83", "M18", "M84",   # moves, positions, extruder mode, motors off
    "M106", "M107",                                                         # the part fan
    "M105", "M114", "M115", "M400",                                         # reports, wait for moves
))
EXTENDED = frozenset(("GET_POSITION", "QUERY_ENDSTOPS", "STATUS", "HELP"))
ALLOWED = CODES | EXTENDED
_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)"
_LINE = re.compile(r"(?:N\d+\s*)?(?P<cmd>[GM]\d+|[A-Z][A-Z_]*)(?P<args>(?:\s*[A-FH-LO-SU-Z](?:%s)?(?=[\s*]|$))*)\s*(?:\*\d+)?\s*" % _NUMBER)
# Heating, spacing removed: Marlin/Klipper nozzle, bed and chamber targets and waits (M104 M109 M140 M190 M141 M191),
# PID tuning (M303), RepRapFirmware's M568 and wait-for-temperatures M116, Klipper's heater commands and heat macros.
_HEAT = re.compile(r"M0*(?:10[49]|14[01]|19[01]|303|568|116)(?!\d)|HEAT|TEMPERATURE|PID_CALIBRATE")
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


def _command(text):
    """(command, it is written in the strict form) for one line without its comment, upper case."""
    m = _LINE.fullmatch(text)
    if not m:
        word = re.match(r"(?:N\d+\s*)?([A-Z0-9_.]+)", text)
        return (word.group(1) if word else text), False
    cmd = m.group("cmd")
    if cmd[0] in "GM" and cmd[1:].isdigit():
        cmd = cmd[0] + str(int(cmd[1:]))   # G01 is G1, as Klipper reads it
    elif m.group("args").strip():
        return cmd, False                  # an extended command takes no parameters here
    return cmd, True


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
        text = raw.split(";", 1)[0].strip()
        if not text:
            continue
        cmd, strict = _command(text.upper())
        if not strict or cmd not in ALLOWED:
            raise ValueError(tr(NOT_ALLOWED) % (n, cmd))
        out.append(text)
    if not out:
        raise ValueError(tr(EMPTY))
    return out
