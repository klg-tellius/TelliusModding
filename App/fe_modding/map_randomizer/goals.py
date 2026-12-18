"""Battle-goal variants of Path of Radiance's chapter scripts, for the FE9 PC Port's map randomizer.

Each story chapter in ``GOALS`` gets one script per other goal it can have, ``Scripts/rnd/<script>_<goal>.cmb``:
the chapter's own script with its win condition switched off and another one added. The port picks the
chapter's goal from the seed (the vanilla one or one of these), loads that script in place of the chapter's,
and shows the goal's text (port/replace/map_randomizer.cpp).

A goal ends the chapter as the game's own do: something sets the ``gf_complete`` flag, and the script's
``on_complete`` event plays the chapter's ending. So a variant only changes what sets it:

* ``rout``: no enemy left (``ForceGetCount(1) == 0`` after each action), as Chapter 3.
* ``boss``: the boss's death; the flag is set at the end of the script's own ``on_death`` event for them (the
  boss's dying words still play), as Chapter 4.
* ``seize``: Ike seizes a square, as Chapter 2. The square is the boss's (a throne, gate or the square the
  boss guards).
* ``defend``: the start of the player's turn N, as Chapter 9's defence; an enemy on the square defended is a
  game over (Chapter 6's ``on_area``).
* ``arrive``: a unit reaches a square (an ``arrive`` location, as Chapter 12).
* ``escape``: Ike reaches a square (an ``escape`` location, as Chapter 7).

The last three are the same in every chapter: their squares and N are placeholders the port fills in when the
battle starts (port/replace/map_randomizer.cpp, which picks them on the map as it is then: the defended square
is Ike's start, the others far from it; N goes with the map's size). The port also lets only the chosen unit
arrive (its death is a game over) and only Ike escape.

Chapters whose goal is part of the story stay as they are: the Prologue and Chapter 1 (Greil's lesson), the
duel (29), the last chapter (31) and Chapter 18 (script numbers), whose battle hands over between maps. The
chapters whose other maps are only story (8, 14, 16, 26) change the battle's goal only. A chapter's turn limit or defeat condition (Chapter 21's 15 turns,
a defence chapter's "enemy seizes") is part of its script and stays with every goal.

    python -m fe_modding.map_randomizer.goals FILES_DIR OUT_DIR

writes every variant under OUT_DIR (``Scripts/rnd/...``, laid out as the disc's files/). FILES_DIR is an
extracted disc's ``files`` folder (US or European).
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fe_modding.formats.cmb import compile_source, decompile, read_cmb, write_cmb
from fe_modding.formats.cmb.source_tools import FunctionSpan, delete_function_source, function_spans

COMPLETE = 'set("gf_complete")'
OFF = 'set("rnd_goal_off")'  # what a switched-off goal sets instead: a flag nothing reads

#: The goals a variant can have, with the bit the port knows them by (port/replace/map_randomizer.cpp).
GOAL_BITS = {"rout": 1, "boss": 2, "seize": 4, "defend": 8, "arrive": 16, "escape": 32}
#: The placeholders the port fills in (port/replace/map_randomizer.cpp kDefendSquare...): squares off every map,
#: and a turn no chapter reaches
DEFEND_SQUARE = (60, 60)
ARRIVE_SQUARE = (61, 61)
ESCAPE_SQUARE = (62, 62)
DEFEND_TURN = 99


@dataclass(frozen=True)
class ChapterGoals:
    script: str  # the chapter's script (and battle map number)
    vanilla: str  # rout | boss | seize | defend | arrive | escape
    boss: str  # the PID whose death ends a boss goal
    seize: Optional[tuple[int, int]]  # the square a seize goal is on (the boss's)
    goals: tuple[str, ...]  # the variants made: the goals of GOAL_BITS this chapter can have
    # the square of the vanilla goal's flag on the map (a seize or arrive chapter's ascendancy_01/attainment_01
    # piece, which its script shows with BuildInstShow): hidden in a variant with another goal
    marker: Optional[tuple[int, int]] = None
    more_markers: tuple[tuple[int, int], ...] = ()  # (a chapter with more than one: Chapter 10's two exits)

    @property
    def markers(self) -> tuple[tuple[int, int], ...]:
        return ((self.marker,) if self.marker is not None else ()) + self.more_markers


# Hand-made per chapter: the boss is the one the chapter's script gives dying words (MS_xx_DIE); a seize square
# is the vanilla seize square, or the square a boss who never moves stands on. Every chapter can have every
# goal but its own, a seize only with a seize square.
def _goals(vanilla: str, seize) -> tuple[str, ...]:
    return tuple(g for g in GOAL_BITS if g != vanilla and (g != "seize" or seize is not None))


def _c(script, vanilla, boss, seize, marker=None, *more) -> "ChapterGoals":
    return ChapterGoals(script, vanilla, boss, seize, _goals(vanilla, seize), marker, tuple(more))


GOALS: dict[str, ChapterGoals] = {g.script: g for g in (
    _c("C02", "seize", "PID_ZAWANAR", (8, 5), (8, 5)),
    _c("C03", "rout", "PID_IKANAU", (18, 9)),
    _c("C04", "boss", "PID_HIBUCCHI", None),
    _c("C05", "boss", "PID_MAIZIN", (5, 6)),
    _c("C06", "defend", "PID_DAKKOWA", None),
    _c("C07", "escape", "PID_EMAKOU", None),
    _c("C08", "rout", "PID_BARUMA", None),
    _c("C09", "defend", "PID_KAMURA", None),
    _c("C10", "seize", "PID_KOTAHU", (6, 23), (6, 23)),
    _c("C11", "escape", "PID_DANOMIRU", None, (6, 2), (7, 2)),
    _c("C12", "arrive", "PID_MAKKOYAR", None, (6, 7)),
    _c("C13", "rout", "PID_CHIGU", None),
    _c("C14", "defend", "PID_NOSHITHI", (38, 21)),
    _c("C15", "boss", "PID_GASIRAMA", (22, 4)),
    _c("C16", "boss", "PID_MWARIM", (7, 1)),
    _c("C17", "seize", "PID_KIMARSI", (14, 6), (14, 6)),
    _c("C19", "rout", "PID_KAYACHE", None),
    _c("C20", "boss", "PID_HOMAS", None),
    _c("C21", "arrive", "PID_SIHARAMU", (24, 7), (24, 7)),
    _c("C22", "seize", "PID_KASATAI", (10, 16), (10, 16)),
    _c("C23", "boss", "PID_SIRKUKO", (11, 4)),
    _c("C24", "seize", "PID_PRAGUE", (15, 7), (15, 7)),
    _c("C25", "arrive", "PID_RIHITORU", None, (13, 10)),
    _c("C26", "rout", "PID_GURORMERU", None),
    _c("C27", "seize", "PID_BEUFORRES", (11, 10), (11, 10)),
    _c("C28", "arrive", "PID_HAHUXEDO", (16, 3), (16, 3)),
    _c("C30", "seize", "PID_KOYUJO", (8, 7), (8, 7)),
)}


class GoalError(Exception):
    pass


def _body(lines: list[str], span: FunctionSpan) -> list[str]:
    """The function's body lines, without blank lines and comments."""
    return [ln for ln in lines[span.def_line:span.last_line] if ln.strip() and not ln.strip().startswith("#")]


def _only_sets_complete(lines: list[str], span: FunctionSpan) -> bool:
    """Whether the function does nothing but end the chapter (possibly after a rout check)."""
    body = [ln.strip() for ln in _body(lines, span)]
    return body == [COMPLETE] or body == ["if ForceGetCount(1) == 0:", COMPLETE]


def switch_off_goal(source: str) -> str:
    """The script without its win condition: a function that only ends the chapter is removed (a seize or
    arrive square loses its command with it); in any other, the line that ends it sets a flag nothing reads."""
    while True:
        lines = source.splitlines()
        spans = function_spans(source)
        whole = next((s for s in spans if _only_sets_complete(lines, s)), None)
        if whole is None:
            break
        source = delete_function_source(source, whole)
    if COMPLETE in source:
        source = source.replace(COMPLETE, OFF)
    return source


def _add_function(source: str, decorator: str, body: list[str]) -> str:
    return source.rstrip("\n") + "\n\n\n# the map randomizer's goal\n" + decorator + "\ndef rnd_goal():\n" + \
        "".join(f"    {ln}\n" for ln in body)


def _end_on_death(source: str, pid: str) -> str:
    """Make the boss's own on_death event end the chapter (at its end), or add one."""
    lines = source.splitlines()
    for span in function_spans(source):
        if span.trigger_values.get("pid") != pid or not any("@on_death" in lines[ln - 1] for ln in span.decorator_lines):
            continue
        if any(ln.startswith("    return") for ln in _body(lines, span)):
            raise GoalError(f"the on_death event for {pid} can return early")
        lines.insert(span.last_line, "    " + COMPLETE)
        return "\n".join(lines) + "\n"
    return _add_function(source, f'@on_death(pid="{pid}")', [COMPLETE])


def add_goal(source: str, chapter: ChapterGoals, goal: str) -> str:
    rout = ["if ForceGetCount(1) == 0:", "    " + COMPLETE]
    if goal == "rout":
        return _add_function(source, "@after_action", rout)
    if goal == "boss":
        return _end_on_death(source, chapter.boss)
    if goal == "seize":
        if chapter.seize is None:
            raise GoalError(f"{chapter.script} has no seize square")
        x, y = chapter.seize
        return _add_function(source, f'@on_location(x={x}, y={y}, action="seize", name="")', [COMPLETE])
    if goal == "defend":
        x, y = DEFEND_SQUARE
        source = _add_function(source, f'@on_area(x1={x}, y1={y}, x2={x}, y2={y}, side="enemy", name=None)',
                               ['set("gf_gameover")'])
        return _add_function(source, f'@before_phase(turn_from={DEFEND_TURN}, turn_to={DEFEND_TURN}, phase="ally")',
                             [COMPLETE])
    if goal in ("arrive", "escape"):
        x, y = ARRIVE_SQUARE if goal == "arrive" else ESCAPE_SQUARE
        return _add_function(source, f'@on_location(x={x}, y={y}, action="{goal}", name="")', [COMPLETE])
    raise GoalError(f"unknown goal {goal}")


def hide_marker(source: str, square: tuple[int, int], *more: tuple[int, int]) -> str:
    """The script with the goal flag on ``square`` (and ``more``) kept hidden: its ``BuildInstShow`` there become
    ``BuildInstHide``, and the first player phase hides it (for a script that never hides it)."""
    squares = (square,) + more
    for x, y in squares:
        source = re.sub(rf"BuildInstShow\(\s*{x}\s*,\s*{y}\s*\)", f"BuildInstHide({x}, {y})", source)
    return source.rstrip("\n") + "\n\n\n# the map randomizer's goal: the old goal's flag stays hidden\n" + \
        '@before_phase(turn_from=1, turn_to=1, phase="ally")\ndef rnd_marker():\n' + \
        "".join(f"    BuildInstHide({x}, {y})\n" for x, y in squares)


def variant_source(source: str, chapter: ChapterGoals, goal: str) -> str:
    if goal not in chapter.goals:
        raise GoalError(f"{chapter.script} has no {goal} variant")
    out = add_goal(switch_off_goal(source), chapter, goal)
    # the vanilla goal's flag, unless it is on the square the new goal seizes (the map then shows a seize flag there)
    if chapter.marker is not None and not (goal == "seize" and chapter.seize == chapter.marker):
        out = hide_marker(out, *chapter.markers)
    # two functions both named rnd_goal (defend's square and turn): give each its own name
    count = 0

    def rename(_m):
        nonlocal count
        count += 1
        return f"def rnd_goal{count if count > 1 else ''}():"

    # (the Map Events villages' events: the port places or switches them off; villages.py)
    from fe_modding.map_randomizer.villages import add_placeholders
    return add_placeholders(re.sub(r"def rnd_goal\(\):", rename, out))


def build_variant(original: bytes, chapter: ChapterGoals, goal: str) -> bytes:
    """The compiled variant of a chapter script (``original``: the disc's Scripts/<script>.cmb)."""
    script = read_cmb(original)
    source, _stats = decompile(script, f"{chapter.script}.cmb")
    return write_cmb(compile_source(variant_source(source, chapter, goal), base=script).script)


def variant_path(script: str, goal: str) -> str:
    return f"Scripts/rnd/{script}_{goal}.cmb"


def build_all(files_dir: Path, out_dir: Path) -> list[str]:
    """Write every variant under ``out_dir``; returns their paths (relative, as on the disc)."""
    written = []
    for chapter in GOALS.values():
        original = (files_dir / "Scripts" / f"{chapter.script}.cmb").read_bytes()
        for goal in chapter.goals:
            rel = variant_path(chapter.script, goal)
            target = out_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(build_variant(original, chapter, goal))
            written.append(rel)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    for rel in build_all(Path(argv[0]), Path(argv[1])):
        print(rel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
