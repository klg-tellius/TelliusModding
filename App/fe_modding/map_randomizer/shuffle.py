"""The FE9 PC Port map randomizer's battle map shuffle: a chapter fought on another chapter's battle.

A chapter (the *slot*) keeps its story before and after the battle; the battle itself (its map, enemies,
reinforcements, talks and recruits during the battle, boss, goal) is the one of the chapter the map comes
from (the *map chapter*). The port picks, per seed, a shuffle of each pool of chapters (similar point in the
story, same structure: with or without a preparations screen) and loads the spliced script of the pair
(``Scripts/rnd/<slot>_on_<map chapter>.cmb``), which this module makes from the two disc scripts:

- the slot's script, without its battle events (the triggers that fire during the battle) and without the
  exports the engine uses to set its map up (FinalDisposition, RestoreSallyDisposition, RegistLocationFlags,
  RegistLocationTT);
- the map chapter's battle events and those exports, its helper functions renamed ``m_<name>``;
- the slot's last opening before the preparations (Opening1, else Opening0) wrapped: the slot's own scenes
  (on its own map, which they load themselves), then its after-preparations scene (Opening2, moved before the
  preparations: it is played on the slot's map), then ``rnd_battle_map``: the map chapter's map loaded and set
  up the way the map chapter's own last opening leaves it (its units placed at once, its event units left out);
- a plain Opening2 (the map chapter's post-preparations placements, then a fade in) when there are
  preparations;
- Startup with both scripts' flags.

The port also points the slot's chapter record at the map chapter's map, goal texts, music and class change
scene for the chapter (the engine reloads the map from the record: preparations, base, a resumed save), loads
the map chapter's message file next to the slot's, and leaves out a unit of the borrowed battle who is already in
the army. The borrowed enemies keep their levels (the pools keep chapters of a similar point in the story; the
slot's record keeps its own bonus levels for auto-levelled enemies).

``python -m fe_modding.map_randomizer.shuffle FILES OUT`` writes ``OUT/Scripts/rnd/*.cmb`` and prints the port's
``kShuffle`` rows.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fe_modding.formats import dispo, fe8data, lz10, pak
from fe_modding.formats.cmb import compile_source, decompile, read_cmb, write_cmb
from fe_modding.formats.cmb.source_tools import FunctionSpan, function_spans, rename_calls

#: Chapters whose battles are swapped among themselves: the chapters with a plain goal (goals.GOALS), by point
#: in the story, the two without preparations apart.
POOLS: tuple[tuple[str, ...], ...] = (
    ("C02", "C03"),
    ("C04", "C05", "C06", "C09"),
    ("C10", "C12", "C13", "C15"),
    ("C17", "C19", "C21", "C22"),
    ("C23", "C24", "C27", "C30"),
)

#: Triggers that fire during the battle: the map chapter's.
BATTLE = {"on_battle", "on_location", "before_phase", "on_area", "on_death", "on_phase", "on_talk", "after_action",
          "on_gameover", "on_select"}
#: Exports the engine calls to set the battle map up: the map chapter's.
MAP_EXPORTS = ("FinalDisposition", "RestoreSallyDisposition", "RegistLocationFlags", "RegistLocationTT")

# The map chapter's set-up calls kept in rnd_battle_map / Opening2 (top-level lines of its openings), with the
# walking ones made instant.
_KEEP = {"SallySetByGroup", "InstantDispos", "InstantDisposFirst", "InstantDisposRank", "InstantDisposSetMode",
         "InstantDisposFirstSetMode", "AllUnitEscape", "BuildInstHide", "BuildInstShow", "SetGrid", "SetCircle", "SetOutLink"}
_INSTANT = {"Dispos": "InstantDispos", "DisposSetMode": "InstantDisposSetMode", "DisposRank": "InstantDisposRank"}
_IKE_ONLY = {"UnitForcedSallyByPID", "UnitDontMoveSallyByPID"}
_EVENT_GROUP = re.compile(r"event|_ev|ev_", re.I)
_CALL = re.compile(r"^    (\w+)\((.*)\)\s*$")


class ShuffleError(Exception):
    pass


@dataclass
class _Script:
    name: str
    source: str
    lines: list[str]
    spans: list[FunctionSpan]

    @classmethod
    def of(cls, name: str, source: str) -> "_Script":
        return cls(name, source, source.splitlines(), function_spans(source))

    def span(self, export: str) -> Optional[FunctionSpan]:
        return next((s for s in self.spans if s.export_id == export), None)

    def text(self, span: FunctionSpan) -> list[str]:
        return self.lines[span.first_line - 1:span.last_line]

    def body(self, span: FunctionSpan) -> list[str]:
        return self.lines[span.def_line:span.last_line]

    def flat_body(self, span: FunctionSpan, depth: int = 0) -> list[str]:
        """The body with its top-level calls of the script's own plain helpers (no parameters) inlined."""
        helpers = {s.name: s for s in self.spans if s.export_id is None and not s.decorator_lines and not s.params}
        out = []
        for ln in self.body(span):
            m = re.match(r"^    (\w+)\(\)\s*$", ln)
            if m and m.group(1) in helpers and depth < 4:
                out += self.flat_body(helpers[m.group(1)], depth + 1)
            else:
                out.append(ln)
        return out

    def decorators(self, span: FunctionSpan) -> set[str]:
        return {re.match(r"\s*@(\w+)", self.lines[ln - 1]).group(1) for ln in span.decorator_lines}


def _is_battle(script: _Script, span: FunctionSpan) -> bool:
    return bool(script.decorators(span) & BATTLE)


def _without_export(lines: list[str], new_name: str) -> list[str]:
    """A function's text without its @export, under another name."""
    out = [ln for ln in lines if not ln.lstrip().startswith("@export")]
    return [re.sub(r"^def \w+\(", f"def {new_name}(", ln) for ln in out]


def _calls(lines: list[str], names: set[str]) -> set[str]:
    found = set()
    for ln in lines:
        code = re.sub(r'"(?:[^"\\]|\\.)*"', '""', ln.split("#", 1)[0])
        found.update(n for n in re.findall(r"\b(\w+)\s*\(", code) if n in names)
    return found


def setup_lines(body: list[str], enemy_groups: Optional[set[str]] = None) -> list[str]:
    """The set-up a map chapter's opening does at the top level, for its battle: placements (instant), the
    preparations' squares, the map's look; units of the story's events left out. With ``enemy_groups``, only
    placements of those groups (all enemies) are kept."""
    out = []
    for ln in body:
        m = _CALL.match(ln)
        if not m:
            continue
        name, args = m.group(1), m.group(2)
        name = _INSTANT.get(name, name)
        if name in _IKE_ONLY:
            if args.strip() == '"PID_IKE"':
                out.append(f"    {name}({args})")
            continue
        if name not in _KEEP:
            continue
        groups = re.findall(r'"([^"]*)"', args)
        if any(_EVENT_GROUP.search(g) for g in groups):
            continue
        if enemy_groups is not None and "Dispos" in name and not all(
                g in enemy_groups or f"{g}_n" in enemy_groups for g in groups):
            continue
        out.append(f"    {name}({args})")
    return out


def _battle_setup(m: _Script, battle_map: str) -> list[str]:
    """What the map chapter's last opening before its preparations does on its battle map, from its last
    top-level MapLoad of it."""
    for export in ("Opening1", "Opening0"):
        span = m.span(export)
        if span is None:
            continue
        body = m.flat_body(span)
        loads = [i for i, ln in enumerate(body) if ln.strip() == f'MapLoad("{battle_map}")' and ln.startswith("    M")]
        if loads:
            return setup_lines(body[loads[-1] + 1:])
    raise ShuffleError(f"{m.name}: no opening loads {battle_map}")


_LOOK = {"SetGrid", "SetCircle", "SetOutLink", "BuildInstHide", "BuildInstShow"} | _IKE_ONLY


def battle_map_lines(m: _Script, battle_map: str) -> list[str]:
    """rnd_battle_map's set-up of the map chapter's battle. With preparations, the way the engine rebuilds a
    battle from a preparations save: RestoreSallyDisposition (the preparations' squares), the player's units on
    them, FinalDisposition (every unit of the battle); then the map's look as the map chapter's last opening
    leaves it. Without, the top-level set-up of that opening (the port starts the army on the squares that
    opening walks it to, as the instant set-up does not walk: map_randomizer.cpp, port_map_rnd_slots)."""
    lines = _battle_setup(m, battle_map)
    sally, final = m.span("RestoreSallyDisposition"), m.span("FinalDisposition")
    if sally is None or final is None:
        return lines
    groups = re.findall(r'SallySetByGroup\("([^"]+)"\)', "\n".join(m.body(sally)))
    out = ["    RestoreSallyDisposition()"] + [f'    InstantDisposFirst("{g}")' for g in groups]
    out.append("    FinalDisposition()")
    return out + [ln for ln in lines if _CALL.match(ln).group(1) in _LOOK]


def splice(slot: _Script, mapc: _Script, battle_map: str, enemy_groups: set[str] = frozenset(),
           slot_triggers: frozenset[str] = frozenset()) -> str:
    """The spliced source: ``slot``'s story around ``mapc``'s battle on ``battle_map``. ``slot_triggers``: the
    slot's battle triggers of those kinds stay (a Radiant Dawn battle fights the slot's own enemies: their talks,
    battle quotes and deaths)."""
    out: list[str] = [f"# The map randomizer's battle map shuffle: {slot.name}'s story, {mapc.name}'s battle ({battle_map})", ""]
    # (the scripts' globals, the slot's and the map chapter's, once each)
    out += list(dict.fromkeys(ln for sc in (slot, mapc) for ln in sc.lines if ln.startswith("global ")))
    pre = "Opening1" if slot.span("Opening1") else "Opening0"
    if slot.span(pre) is None:
        raise ShuffleError(f"{slot.name}: no {pre}")
    prep = slot.span("Opening2") is not None
    if prep != (mapc.span("Opening2") is not None):
        raise ShuffleError(f"{slot.name} and {mapc.name}: one has preparations, the other not")

    # the slot's map exports its own code calls, under names of their own
    def kept_trigger(s: FunctionSpan) -> bool:
        return _is_battle(slot, s) and bool(slot.decorators(s) & slot_triggers)

    slot_kept = [s for s in slot.spans if (not _is_battle(slot, s) or kept_trigger(s)) and s.export_id not in MAP_EXPORTS]
    called = _calls([ln for s in slot_kept for ln in slot.text(s)], set(MAP_EXPORTS))
    renames = {name: f"s_{name}" for name in called}

    # the map chapter's battle events, map exports and the helpers they call (renamed m_<name>)
    m_names = {s.name for s in mapc.spans}
    take = [s for s in mapc.spans if _is_battle(mapc, s) or s.export_id in MAP_EXPORTS]
    helpers = {s.name: s for s in mapc.spans if s.export_id is None and not mapc.decorators(s)}
    seen = {s.name for s in take}
    todo = list(take)
    while todo:
        s = todo.pop()
        for name in _calls(mapc.text(s), m_names) & set(helpers) - seen:
            seen.add(name)
            take.append(helpers[name])
            todo.append(helpers[name])
    m_renames = {s.name: f"m_{s.name}" for s in take if s.export_id is None}

    for s in slot.spans:
        text = slot.text(s)
        if _is_battle(slot, s) and not kept_trigger(s):
            continue
        if s.export_id in MAP_EXPORTS:
            if s.export_id in renames:
                out += _without_export(text, renames[s.export_id]) + [""]
            continue
        if s.export_id == "Startup":
            out += _startup(slot, mapc, s) + [""]
            continue
        if s.export_id == pre:
            out += _without_export(text, "rnd_slot_opening") + [""]
            continue
        if s.export_id == "Opening2":
            out += _without_export(text, "rnd_slot_prep_scene") + [""]
            continue
        out += text + [""]
    for old, new in renames.items():
        out = rename_calls("\n".join(out), old, new).splitlines()
    out = [ln.replace(f"{_MAP_LOCATION_FLAGS}()", "RegistLocationFlags()") for ln in out]

    chunk = []
    for s in take:
        chunk += mapc.text(s) + [""]
    chunk_src = "\n".join(chunk)
    for old, new in m_renames.items():
        chunk_src = re.sub(rf"^def {re.escape(old)}\(", f"def {new}(", chunk_src, flags=re.M)
        chunk_src = rename_calls(chunk_src, old, new)
    out += [f"# {mapc.name}'s battle"] + chunk_src.splitlines()

    out += ["", "# the battle map: the slot's scenes are over", "def rnd_battle_map():", "    Fade(3, 500)",
            "    FadeWait()", "    AllUnitEscape()", "    MapFree()", f'    MapLoad("{battle_map}")']
    out += battle_map_lines(mapc, battle_map)
    out += ["    Fade(2, 500)", "    FadeWait()", ""]
    out += ["@export", f"def {pre}():", "    rnd_slot_opening()"]
    if prep:
        out.append("    rnd_slot_prep_scene()")
    out += ["    rnd_battle_map()", ""]
    if prep:
        out += ["@export", "def Opening2():"]
        final = mapc.span("FinalDisposition")
        placed = set(re.findall(r'"([^"]+)"', "\n".join(mapc.body(final)))) if final else set()
        out += setup_lines(mapc.flat_body(mapc.span("Opening2")), set(enemy_groups) - placed)
        out += ["    ENVSilentOff()", "    Fade(7, 150)", "    WaitF(1)", '    InstantUnitFocusByPID("PID_IKE")',
                "    FadeWait()", ""]
    return "\n".join(out) + "\n"


_MAP_LOCATION_FLAGS = "rnd_map_location_flags_call"


def _startup(slot: _Script, mapc: _Script, span: FunctionSpan) -> list[str]:
    """The slot's Startup with the map chapter's flags (regist) and its location flags' registration."""
    text = slot.text(span)
    have = {ln.strip() for ln in text}
    m_start = mapc.span("Startup")
    extra = []
    if m_start is not None:
        extra = [ln for ln in mapc.body(m_start) if ln.strip().startswith("regist(") and ln.strip() not in have]
    has_loc = mapc.span("RegistLocationFlags") is not None
    out = [ln for ln in text if has_loc or ln.strip() != "RegistLocationFlags()"]
    last = max(i for i, ln in enumerate(out) if ln.startswith("def ") or ln.strip().startswith("regist("))
    out[last + 1:last + 1] = extra
    if has_loc:  # (the map's own, beside the slot's renamed one: a token the renames leave, see splice)
        out.append(f"    {_MAP_LOCATION_FLAGS}()")
    return out


# ---- the disc


def _chapters(files_dir: Path) -> dict[str, fe8data.ChapterRecord]:
    records = fe8data.read_chapter_data((files_dir / "FE8Data.bin").read_bytes())
    return {r.script: r for r in records if r.script}


def _source(files_dir: Path, script: str):
    raw = read_cmb((files_dir / "Scripts" / f"{script}.cmb").read_bytes())
    return raw, decompile(raw, f"{script}.cmb")[0]


def _groups(files_dir: Path, battle_map: str):
    raw = lz10.decompress((files_dir / "zmap" / battle_map / "dispos.cmp").read_bytes())
    for entry in pak.read_pak_entries(raw):
        for section in dispo.read_dispo_bytes(pak.read_pak_file_content(raw, entry)):
            units = [{dispo.field_name(fl.index): fl.value for fl in u.fields if dispo.field_name(fl.index)}
                     for u in section.units]
            yield section.name, units


def enemy_groups(files_dir: Path, battle_map: str) -> set[str]:
    """A map's groups whose units are all enemies (faction 1)."""
    return {name for name, units in _groups(files_dir, battle_map) if units and all(u.get("faction") == 1 for u in units)}


def build_all(files_dir: Path, out_dir: Path) -> list[str]:
    """Write every pair's spliced script; return the port's kShuffle rows."""
    chapters = _chapters(files_dir)
    rows = []
    sources = {}
    for pool_index, pool in enumerate(POOLS):
        for script in pool:
            record = chapters[script]
            sources[script] = _source(files_dir, script)
            rows.append(f'    {{{pool_index}, {record.chapter_id}, "{script}"}},')
        for slot in pool:
            for mapc in pool:
                if slot == mapc:
                    continue
                raw, source = sources[slot]
                spliced = splice(_Script.of(slot, source), _Script.of(mapc, sources[mapc][1]),
                                 chapters[mapc].map_name, enemy_groups(files_dir, chapters[mapc].map_name))
                data = write_cmb(compile_source(spliced, base=raw).script)
                path = out_dir / "Scripts" / "rnd" / f"{slot}_on_{mapc}.cmb"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-2].strip())
        return 2
    rows = build_all(Path(argv[0]), Path(argv[1]))
    print("\n".join(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
