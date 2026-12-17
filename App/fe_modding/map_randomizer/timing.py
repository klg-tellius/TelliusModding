"""Reinforcement turn triggers of Path of Radiance's chapter scripts, for the FE9 PC Port's map randomizer.

With Reinforcement Timing on, the port moves each of these triggers' turn window a turn or two earlier or
later after the chapter's script loads (port/replace/map_randomizer.cpp). A trigger is listed when:

* it is a ``before_phase`` or ``on_phase`` event (trigger kinds 3 and 6) of a story chapter's script;
* its window starts on turn 2 or later (turn 1's and "every turn" ones are the chapter's opening);
* it brings reinforcement groups (``..._z01``, ``..._zoen``: no story ``ev`` group) and does nothing else the
  story sees (no talk, camera, tutorial, map change or goal);
* no other turn event of the script has the same kind, window and phase (the port finds a trigger by those).

The same goes for the ``on_area`` events (trigger kind 4) that start reinforcements and nothing else the story
sees, bringing them or setting a flag that another event brings them by (``get("<flag>")``): the port moves their
zone a few squares (``AreaTrigger``; a zone counted from the map's right or bottom edge stays).

The port's tables are this module's output, pasted into map_randomizer.cpp:

    python -m fe_modding.map_randomizer.timing FILES_DIR

FILES_DIR is an extracted disc's ``files`` folder; the North American and European scripts give the same table.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from fe_modding.formats.cmb import decompile, read_cmb
from fe_modding.formats.cmb.source_tools import function_spans

#: The chapters whose reinforcements can move: the story chapters but the Prologue, Chapter 1 and the duel.
CHAPTERS = [f"C{n:02d}" for n in range(2, 32) if n != 29]
PHASES = {"player": 0, "enemy": 1, "ally": 2, "partner": 3}
_STORY = re.compile(r"TalkEvent|Tut\w*\(|MapLoad|Camera\w*\(|UnitMove|set\(\"gf_|Event\w*Talk|Movie")


@dataclass(frozen=True)
class TurnTrigger:
    script: str
    kind: int  # 3 before_phase, 6 on_phase
    turn_from: int
    turn_to: int
    phase: int  # 0 player, 1 enemy, 2 ally, 3 partner


@dataclass(frozen=True)
class AreaTrigger:
    script: str
    x1: int
    y1: int
    x2: int
    y2: int
    side: int  # the army that sets it off (-1 any)


SIDES = {"player": 0, "enemy": 1, "ally": 2, "partner": 3}


def _brings_reinforcements(body: str) -> bool:
    groups = re.findall(r'"([^"]+)"', " ".join(re.findall(r"Dispos\w*\(([^)]*)\)", body)))
    reinforces = any(re.search(r"_(z\d|zoen|dispos_z)", g) and "ev" not in g for g in groups)
    return reinforces and not _STORY.search(body)


def area_triggers(source: str, script: str) -> list[AreaTrigger]:
    """The script's on_area events that bring reinforcements and nothing else, with a zone of its own."""
    lines = source.splitlines()
    spans = function_spans(source)
    bodies = ["\n".join(lines[sp.def_line:sp.last_line]) for sp in spans]
    # the flags whose events bring reinforcements
    wave_flags = set()
    for body in bodies:
        if _brings_reinforcements(body):
            wave_flags.update(re.findall(r'get\("([^"]+)"\)', body))
    out = []
    for span, body in zip(spans, bodies):
        if span.trigger_type != 4:
            continue
        tv = span.trigger_values
        x1, y1, x2, y2 = (tv.get(k) or 0 for k in ("x1", "y1", "x2", "y2"))
        if x2 <= 0 or y2 <= 0:
            continue  # (counted from the map's far edge)
        sets = set(re.findall(r'set\("([^"]+)"\)', body)) - {tv.get("name")}
        if _brings_reinforcements(body) or (not _STORY.search(body) and sets & wave_flags):
            out.append(AreaTrigger(script, x1, y1, x2, y2, SIDES.get(tv.get("side"), -1)))
    key = Counter((a.x1, a.y1, a.x2, a.y2, a.side) for a in out)
    return [a for a in out if key[(a.x1, a.y1, a.x2, a.y2, a.side)] == 1]


def _turn_events(source: str, script: str):
    lines = source.splitlines()
    for span in function_spans(source):
        if span.trigger_type not in (3, 6):
            continue
        tv = span.trigger_values
        phase = PHASES.get(tv.get("phase"), -1)
        trigger = TurnTrigger(script, span.trigger_type, tv.get("turn_from") or 0, tv.get("turn_to") or 0, phase)
        body = "\n".join(lines[span.def_line:span.last_line])
        yield trigger, _brings_reinforcements(body)


def reinforcement_triggers(source: str, script: str) -> list[TurnTrigger]:
    events = list(_turn_events(source, script))
    shared = Counter(t for t, _ in events)
    return [t for t, ok in events if ok and t.turn_from >= 2 and t.phase >= 0 and shared[t] == 1]


def table(files_dir: Path) -> list[TurnTrigger]:
    out = []
    for script in CHAPTERS:
        source, _ = decompile(read_cmb((files_dir / "Scripts" / f"{script}.cmb").read_bytes()))
        out += reinforcement_triggers(source, script)
    return out


def area_table(files_dir: Path) -> list[AreaTrigger]:
    out = []
    for script in CHAPTERS:
        source, _ = decompile(read_cmb((files_dir / "Scripts" / f"{script}.cmb").read_bytes()))
        out += area_triggers(source, script)
    return out


def area_cpp_rows(rows: list[AreaTrigger]) -> str:
    return "".join(f'    {{"{a.script}", {a.x1}, {a.y1}, {a.x2}, {a.y2}, {a.side}}},\n' for a in rows)


def cpp_rows(rows: list[TurnTrigger]) -> str:
    return "".join(f'    {{"{t.script}", {t.kind}, {t.turn_from}, {t.turn_to}, {t.phase}}},\n' for t in rows)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    print(cpp_rows(table(Path(argv[0]))), end="")
    print("// kAreaEvents")
    print(area_cpp_rows(area_table(Path(argv[0]))), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
