"""Borrowed battle maps for the FE9 PC Port's map randomizer (Battle Map Shuffle, Radiant Dawn Maps).

A story chapter (the *slot*) keeps its story before and after the battle, its own enemies (as many, as strong, its
boss, its reinforcements on its own turns), and its talks, battle quotes and deaths during the battle; the battle is
fought on another map of the same size, from Path of Radiance or Radiant Dawn. The maps are pooled by their playable
size (``POOLS``), so an army is neither cramped nor lost; the port gives each slot one of its pool's other maps, each
as likely as the next (port/replace/map_randomizer.cpp).

Per map of a pool, :func:`build_all` writes ``zmap/rnd/<map>/dispos.cmp``: the map's player squares and, for each
slot of the pool, the slot's enemies on the map's enemy squares (:func:`rd_maps.place_armies`: the boss on the map's
boss square, the strongest squares the strongest units, a unit that cannot stand on its square taking a class of its
tier that can, the rest on the free squares nearest the others; its waves walk in where the map's do). A Path of
Radiance map (``pb<nn>``, Chapter <nn>'s own) gets a copy of its ``map.cmp`` beside it (the port loads a map's units
from its own folder); a Radiant Dawn one's (``rd<nnnn>``) is :mod:`rd_maps`' conversion.

And per slot and map, ``Scripts/rnd/<slot>_on_<map>.cmb``: the slot's script around a battle of that map
(:func:`rd_maps.battle_source` through :func:`shuffle.splice`) with

* a Path of Radiance map's own furniture: its chests, villages (and their destruction) and doors, with their flags
  and the talks they play (the port loads the map chapter's message file next to the slot's), its ballistae and
  pits; the flag of its own goal hidden;
* the slot's own goal switched off and every goal kind in its place (:func:`goal_block`): the port switches one on
  when the battle starts. Rout and boss read a flag (``rnd_g_rout``, ``rnd_g_boss``, set by the port); seize,
  defend, arrive and escape are on squares off the map (``SEIZE_SQUARE`` and :mod:`goals`' placeholders) that the
  port moves onto the map for the goal it picks (seize: the slot's boss's square on this map).

    python -m fe_modding.map_randomizer.borrow POR_FILES RD_FILES OUT

prints the port's ``kBorrowMaps`` and ``kBorrowPairs`` rows. RD_FILES may be ``-`` (no Radiant Dawn maps).
"""
from __future__ import annotations

import re
import sys
from typing import Optional
from pathlib import Path

from fe_modding.formats import dispo, map_file
from fe_modding.formats.cmb import compile_source, write_cmb
from fe_modding.formats.cmb.source_tools import function_spans
from fe_modding.map_randomizer import goals, markers, prologue, rd_maps, shuffle, villages
from fe_modding.map_randomizer.goals import COMPLETE, GOAL_BITS

#: Path of Radiance story chapters and Radiant Dawn battle maps by playable size (the squares inside the map's
#: border): small (up to 300), medium (up to 470), large (up to 620), huge, and tiny (the Prologue, the Black
#: Knight's duel and Radiant Dawn's smallest maps). bmap0103 plays as a small map (its border is set wide), and so
#: does bmap0105 (Radiant Dawn's chapter 1-4, a chapter's map, not a prologue's). Radiant Dawn's biggest map,
#: bmap0107 (chapter 1-6), holds two battles that do not meet (SPLIT_MAPS): its top half (514 walkable squares)
#: plays in the huge pool, its bottom half (200) in the small one. Chapter
#: 17's parts hand over to each other and stay out. The tiny pool is last, so the others keep their numbers.
POOLS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("C02", "C03", "C04", "C05", "C06"),
     ("bmap0102", "bmap0103", "bmap0104", "bmap0105", "bmap0106", "bmap0107a", "bmap0201", "bmap0202", "bmap0302", "bmap0407a",
      "bmap0407d")),
    (("C07", "C08", "C11", "C14", "C21", "C23", "C24"),
     ("bmap0108", "bmap0111", "bmap0203", "bmap0205", "bmap0301", "bmap0307", "bmap0310", "bmap0312", "bmap0401",
      "bmap0405", "bmap0407b", "bmap0407c", "bmap0407e")),
    (("C09", "C10", "C12", "C13", "C15", "C16", "C17", "C20", "C26"),
     ("bmap0109", "bmap0204", "bmap0304", "bmap0305", "bmap0306", "bmap0311", "bmap0313", "bmap0314", "bmap0402",
      "bmap0403", "bmap0404")),
    (("C19", "C22", "C25", "C27", "C28", "C30", "C31"),
     ("bmap0107b", "bmap0303", "bmap0308", "bmap0309", "bmap0315", "bmap0406")),
    (("C01", "C29"),
     ("bmap0101", "bmap0110")),
)
#: Radiant Dawn maps two battles share, each half a map of its own: entry -> (the disc's map, the half's letter)
SPLIT_MAPS: dict[str, tuple[str, str]] = {"bmap0107a": ("bmap0107", "a"), "bmap0107b": ("bmap0107", "b")}


def disc_map_of(rd_map: str) -> tuple[str, Optional[str]]:
    """A pool entry's Radiant Dawn map on the disc and the half of it that plays (None: the whole map)."""
    return SPLIT_MAPS.get(rd_map, (rd_map, None))


#: The tiny pool: its maps need no enemy square and one player square (its slots bring few units; the Prologue's
#: enemies come by its turns)
TINY = 4
#: Slots that keep their own goal on a borrowed map (no goal kinds of the randomizer's): the Prologue (its whole
#: lesson: Boyd, then Greil), the duel (the Black Knight) and the last chapter (Ashnard, and on Hard his second
#: form), with the triggers of the slot's own that come along besides its talks, battle quotes and deaths (the
#: groups they place come too: rd_maps.carried_groups)
OWN_GOAL: dict[str, frozenset[str]] = {
    "C01": frozenset({"on_phase", "before_phase", "after_action", "on_select"}),
    "C29": frozenset(),
    "C31": frozenset({"after_action"}),
}
#: Slots that never fight on another map (their map still lends itself). The Prologue does, but whole: its scenes
#: walk its people on set squares, so its layout moves onto the map (:mod:`prologue`)
OWN_MAP: frozenset[str] = frozenset()
SIZE_LIMITS = (300, 470, 620)

#: The seize goal's placeholder square (the others are goals.py's)
SEIZE_SQUARE = (63, 63)
#: The flags the port sets for a rout or boss goal
ROUT_FLAG, BOSS_FLAG = "rnd_g_rout", "rnd_g_boss"
#: A Path of Radiance map's events that come with it: its chests, villages and doors
FURNITURE = frozenset({"chest", "visit", "destroy_house", "door"})
_PLACES = re.compile(r"Dispos|UnitAppear|UnitMove|MapLoad|MapChange|gf_complete|gf_gameover")


#: Player squares a borrowed map has at least (more than any slot deploys): a map with fewer gets the free squares
#: nearest its own, where Ike can stand
PLAYER_SQUARES = 16


def more_squares(ground: rd_maps.Ground, squares: list, enemies: list) -> list:
    """``squares`` and, up to ``PLAYER_SQUARES``, the free squares nearest them that Ike's class stands on (none
    where an enemy starts)."""
    F = dispo.FIELD
    out = list(squares)
    taken = set(out) | {(e.values[F["pos2_x"]], e.values[F["pos2_y"]]) for e in enemies}
    if not out:
        return out
    for x, y in rd_maps._near(ground, out, [], taken):
        if len(out) >= PLAYER_SQUARES:
            break
        if ground.stands("JID_RANGER", x, y) and min(abs(x - a) + abs(y - b) for a, b in out) <= 2:
            out.append((x, y))
            taken.add((x, y))
    return out


def size_pool(area: int) -> int:
    return next((k for k, limit in enumerate(SIZE_LIMITS) if area <= limit), len(SIZE_LIMITS))


def por_name(battle_map: str) -> str:
    """A borrowed Path of Radiance map's folder and name: ``bmap05`` -> ``pb05``."""
    return "pb" + battle_map[4:]


# ---------------------------------------------------------------------------------------------------- a PoR map

def por_sites(por_files: Path, data: rd_maps.PorData, script: shuffle._Script, battle_map: str):
    """A Path of Radiance chapter's map as :func:`rd_maps.place_armies` takes one: its enemies (where its own
    battle starts them and where its waves come in), its player squares (Ike's first) and its waves."""
    army = rd_maps.slot_army(por_files, script, battle_map)
    enemies, waves = [], []
    for r in rd_maps.RANKS:
        enemies += [rd_maps._Rd("first", r, list(u), (), rd_maps._strength(u, data)) for u in army.start[r]]
    for k, (turn, phase, by_rank) in enumerate(army.waves):
        group = f"z{k + 1:02d}"
        for r in rd_maps.RANKS:
            enemies += [rd_maps._Rd(group, r, list(u), (), rd_maps._strength(u, data)) for u in by_rank[r]]
        waves.append((turn, phase, [group]))
    F = dispo.FIELD
    files = rd_maps._sections(por_files, battle_map)
    squares, ike = [], None
    for rank in ("c", "n"):
        for name, units in files.get(rank, {}).items():
            if "mikata" not in name:
                continue
            for u in units:
                sq = (u[F["pos2_x"]], u[F["pos2_y"]])
                if u[F["pid"]] == "PID_IKE" and ike is None:
                    ike = sq
                if sq not in squares:
                    squares.append(sq)
    if ike is not None:
        squares.remove(ike)
        squares.insert(0, ike)
    return enemies, squares, waves


def furniture(script: shuffle._Script, battle_map: str) -> tuple[list[str], str]:
    """A Path of Radiance chapter's map furniture: the set-up lines its map needs (ballistae, pits, its look, its
    goal flag hidden) and the text of its chest, village and door events with the helpers and location flags they
    use."""
    setup = [ln.strip() for ln in script.lines if re.match(r"\s+(SetShooter|SetPit)\(", ln)]
    try:
        setup += [ln.strip() for ln in shuffle._battle_setup(script, battle_map)
                  if shuffle._CALL.match(ln).group(1) in shuffle._LOOK - shuffle._IKE_ONLY]
    except shuffle.ShuffleError:
        pass
    own = goals.GOALS.get(script.name)
    for x, y in own.markers if own is not None else ():
        setup.append(f"BuildInstHide({x}, {y})")
    setup = list(dict.fromkeys(setup))
    chunks = []
    for span in script.spans:
        decos = script.decorators(span)
        text = script.text(span)
        if "on_location" in decos:
            action = span.trigger_values.get("action")
            if action in FURNITURE and not _PLACES.search("\n".join(text)):
                chunks.append(text)
        elif span.export_id in ("RegistLocationFlags", "RegistLocationTT"):
            chunks.append(text)
        elif span.export_id is None and not decos and not span.params:
            chunks.append(text)  # (a helper: the splice takes the ones the events call)
    return setup, "\n\n".join("\n".join(t) for t in chunks)


# ---------------------------------------------------------------------------------------------------- the goals

def _boss_on_death(source: str, pid: str) -> str:
    """The slot's own on_death event for its boss ends the battle when the boss goal is on (at its end and before
    every early return), or a new one does."""
    gate = [f'if get("{BOSS_FLAG}"):', f"    {COMPLETE}"]
    lines = source.splitlines()
    for span in function_spans(source):
        if span.trigger_values.get("pid") != pid or not any("@on_death" in lines[ln - 1] for ln in span.decorator_lines):
            continue
        end = span.last_line  # (the body: lines[def_line:last_line])
        lines.insert(end, "\n".join("    " + g for g in gate))
        for i in range(end - 1, span.def_line - 1, -1):
            m = re.match(r"^(\s+)return\b", lines[i])
            if m:
                lines.insert(i, "\n".join(m.group(1) + g for g in gate))
        return "\n".join(lines) + "\n"
    return source.rstrip("\n") + f'\n\n\n@on_death(pid="{pid}")\ndef rnd_goal_boss():\n' + \
        "".join(f"    {g}\n" for g in gate)


def goal_block() -> str:
    """Every goal kind, each off until the port switches it on (port/replace/map_randomizer.cpp)."""
    sx, sy = SEIZE_SQUARE
    dx, dy = goals.DEFEND_SQUARE
    ax, ay = goals.ARRIVE_SQUARE
    ex, ey = goals.ESCAPE_SQUARE
    turn = goals.DEFEND_TURN
    return "\n".join([
        "", "", "# the map randomizer's goals: the port switches one on",
        "@after_action", "def rnd_goal_rout():", f'    if get("{ROUT_FLAG}"):', "        if ForceGetCount(1) == 0:",
        f"            {COMPLETE}", "",
        f'@on_location(x={sx}, y={sy}, action="seize", name="")', "def rnd_goal_seize():", f"    {COMPLETE}", "",
        f'@on_area(x1={dx}, y1={dy}, x2={dx}, y2={dy}, side="enemy", name=None)', "def rnd_goal_defended():",
        '    set("gf_gameover")', "",
        f'@before_phase(turn_from={turn}, turn_to={turn}, phase="ally")', "def rnd_goal_defend():", f"    {COMPLETE}", "",
        f'@on_location(x={ax}, y={ay}, action="arrive", name="")', "def rnd_goal_arrive():", f"    {COMPLETE}", "",
        f'@on_location(x={ex}, y={ey}, action="escape", name="")', "def rnd_goal_escape():", f"    {COMPLETE}", ""])


def borrowed_source(slot: shuffle._Script, battle: shuffle._Script, new: str, boss: str | None,
                    ally_groups: frozenset[str] = frozenset()) -> str:
    # (the allies the slot's scene after the preparations placed: the battle's Opening2 places them on this map)
    spliced = shuffle.splice(slot, battle, new, enemy_groups=ally_groups, slot_triggers=rd_maps.SLOT_TRIGGERS)
    out = goals.switch_off_goal(spliced)
    if boss:
        out = _boss_on_death(out, boss)
    return out.rstrip("\n") + "\n" + goal_block()


def goal_bits(boss: str | None, boss_square) -> int:
    bits = GOAL_BITS["rout"] | GOAL_BITS["defend"] | GOAL_BITS["arrive"] | GOAL_BITS["escape"]
    if boss:
        bits |= GOAL_BITS["boss"]
        if boss_square is not None:
            bits |= GOAL_BITS["seize"]
    return bits


# ---------------------------------------------------------------------------------------------------- the build

def defend_turns(map_bin: bytes) -> int:
    """How many turns a defend goal lasts on a map: 6 on a 15 x 15 field up to 12 on a field of 1400 squares (the
    field: the map less its grid inset on each side). The port's map window reads the number from the goal's key
    when the script loads, before the map is in, so it is worked out here."""
    m = map_file.read_map_bytes(map_bin)
    inset = m.extra.grid_buffer if m.extra is not None else 0
    area = max(0, m.capacity.x_size - 2 * inset) * max(0, m.capacity.y_size - 2 * inset)
    n = 6 + int((area - 225) * 6 / (1400 - 225))  # (truncated toward 0, as in C++)
    return min(12, max(6, n))


def defend_rows(por_files: Path, rd_files: Path | None) -> list[str]:
    """The port's kDefendTurns rows: per battle map it can be given a defend goal on (a chapter with goal variants,
    by its script; a borrowed map, by its name), the turns."""
    chapters = shuffle._chapters(por_files)
    rows = {}
    for script in sorted(set(goals.GOALS) | {s for scripts, _rd in POOLS for s in scripts}):
        bm = chapters[script].map_name
        n = defend_turns(rd_maps._map_bin((por_files / "zmap" / bm / "map.cmp").read_bytes()))
        rows[script] = n
        rows[por_name(bm)] = n
    for _scripts, rd_list in POOLS if rd_files is not None else ():
        for rd_map in rd_list:
            try:
                cmp_ = rd_maps.convert_map((rd_files / "zmap" / disc_map_of(rd_map)[0] / "map.cmp").read_bytes(),
                                           disc_map_of(rd_map)[0], rd_maps.rd_name(rd_map))
            except Exception:  # noqa: BLE001 - (as build_all: a map that does not convert stays out)
                continue
            rows[rd_maps.rd_name(rd_map)] = defend_turns(rd_maps._map_bin(cmp_))
    return [f'    {{"{k}", {v}}},' for k, v in rows.items()]


def build_all(por_files: Path, rd_files: Path | None, out_dir: Path) -> tuple[list[str], list[str]]:
    """Write every borrowed map's units and every slot's script; returns the port's kBorrowMaps and kBorrowPairs
    rows."""
    chapters = shuffle._chapters(por_files)
    data = rd_maps.PorData(por_files)
    map_rows, pair_rows, made_from, rd_village_rows = [], [], [], []
    for pool_index, (scripts, rd_list) in enumerate(POOLS):
        sources = {s: shuffle._source(por_files, s) for s in scripts}
        parsed = {s: shuffle._Script.of(s, sources[s][1]) for s in scripts}
        armies = {s: rd_maps.slot_army(por_files, parsed[s], chapters[s].map_name) for s in scripts}
        for s in scripts:
            if OWN_GOAL.get(s):
                armies[s].carried = rd_maps.carried_groups(por_files, parsed[s], chapters[s].map_name, OWN_GOAL[s])
        maps = []  # (name, map chapter or None, enemies, squares, waves, ranks, map.bin, setup, extra)
        for s in scripts:
            battle_map = chapters[s].map_name
            enemies, squares, waves = por_sites(por_files, data, parsed[s], battle_map)
            setup, extra = furniture(parsed[s], battle_map)
            map_cmp = (por_files / "zmap" / battle_map / "map.cmp").read_bytes()
            maps.append((por_name(battle_map), s, battle_map, enemies, squares, waves,
                         {r: (r,) for r in rd_maps.RANKS}, map_cmp, setup, extra))
        for rd_map in rd_list if rd_files is not None else ():
            disc_map, half = disc_map_of(rd_map)
            rd_dir = rd_files / "zmap" / disc_map
            try:
                map_cmp = rd_maps.convert_map((rd_dir / "map.cmp").read_bytes(), disc_map, rd_maps.rd_name(rd_map))
                enemies, squares = rd_maps._rd_units(rd_dir, disc_map, half)
            except Exception as e:  # noqa: BLE001 - a map that does not convert stays out
                print(f"# {rd_map}: {e}", file=sys.stderr)
                continue
            rd_script = rd_files / "Scripts" / f"C{disc_map[4:]}.cmb"
            rd_source = ""
            if rd_script.exists():
                from fe_modding.formats.cmb import decompile, read_cmb
                rd_source = decompile(read_cmb(rd_script.read_bytes()), rd_script.name)[0]
            waves = rd_maps.reinforcements(rd_source, disc_map, {e.group for e in enemies})
            # (its doors and breakable walls: Path of Radiance doors)
            _flags, doors = rd_maps.door_script(rd_maps._map_bin((rd_dir / "map.cmp").read_bytes()))
            maps.append((rd_maps.rd_name(rd_map), None, disc_map, enemies, squares, waves, rd_maps.RD_SOURCES, map_cmp,
                         [], doors))
        for name, own, battle_map, enemies, squares, waves, ranks, map_cmp, setup, extra in maps:
            slots = {s: a for s, a in armies.items() if s != own and s not in OWN_MAP}
            ground = rd_maps.Ground(rd_maps._map_bin(map_cmp), data)
            # (the Prologue, moved whole: on a map where its layout fits)
            prologue_at = prologue.layout(ground) if prologue.SCRIPT in slots else None
            if prologue.SCRIPT in slots and prologue_at is None:
                print(f"# {prologue.SCRIPT} on {name}: no room for the Prologue", file=sys.stderr)
                del slots[prologue.SCRIPT]
            squares = more_squares(ground, squares, enemies)
            try:
                allies: dict = {}
                dispos, battles, _sq = rd_maps.place_armies(enemies, squares, ranks, battle_map, name, ground, slots, waves,
                                                            allies, least=(0, 1) if pool_index == TINY else
                                                            (rd_maps.MIN_ENEMIES, rd_maps.MIN_SQUARES))
            except rd_maps.RdMapError as e:
                print(f"# {name}: {e}", file=sys.stderr)
                continue
            # (every goal's flag, parked: the port moves the chosen goal's onto its square)
            map_cmp = markers.with_goal_flags(
                map_cmp, markers.por_donors(por_files) if own is not None else markers.rd_donors(rd_files))
            # (a Path of Radiance map's village kits, for Map Events: villages.py)
            rd_villages = own is None and not villages.rd_indoor(rd_files, battle_map)
            if own is not None:
                map_cmp = villages.with_kits(por_files, battle_map, map_cmp)
            elif rd_villages:
                map_cmp = villages.with_rd_kits(rd_files, map_cmp)
            vil_source = ""
            if prologue_at is not None:
                dispos = prologue.with_groups(por_files, dispos, name, prologue_at)
            folder = out_dir / "zmap" / "rnd" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "dispos.cmp").write_bytes(dispos)
            # (a Path of Radiance map's is the disc's own: the port's map-goals patch has it from there; a Radiant
            # Dawn map's is converted: rd-maps, made from the Radiant Dawn disc)
            (folder / "map.cmp").write_bytes(map_cmp)
            made_from.append(f"{name} " + " ".join(dict.fromkeys(
                ([battle_map] if own is not None else []) + [chapters[s].map_name for s in slots])))
            map_rows.append(f'    {{{pool_index}, "{name}", "{own or ""}"}},')
            for slot in slots:
                raw, _src = sources[slot]
                if slot == prologue.SCRIPT:
                    source = villages.add_placeholders(prologue.moved_source(_src, prologue_at, name))
                    path = out_dir / "Scripts" / "rnd" / f"{slot}_on_{name}.cmb"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(write_cmb(compile_source(source, base=raw).script))
                    # (its own goal; Greil's square as the boss's)
                    gx, gy = prologue_at(10, 5)
                    pair_rows.append(f'    {{"{slot}", "{name}", 0, {gx}, {gy}}},')
                    continue
                prep = parsed[slot].span("Opening2") is not None
                first, wave_groups, boss_square = battles[slot]
                flags = (ROUT_FLAG, BOSS_FLAG)
                battle_text = rd_maps.battle_source(name, first, wave_groups, prep, setup, extra, flags, goal=False,
                                                    allies=allies.get(slot, ()))
                vil_source += battle_text
                battle = shuffle._Script.of(name, battle_text)
                boss = goals.GOALS[slot].boss if slot in goals.GOALS else None
                ally_groups = frozenset(g for _a, g in allies.get(slot, ()))
                try:
                    if slot in OWN_GOAL:
                        source = villages.add_placeholders(shuffle.splice(
                            parsed[slot], battle, name, enemy_groups=ally_groups,
                            slot_triggers=rd_maps.SLOT_TRIGGERS | OWN_GOAL[slot]))
                    else:
                        source = villages.add_placeholders(borrowed_source(parsed[slot], battle, name, boss, ally_groups))
                    data_cmb = write_cmb(compile_source(source, base=raw).script)
                except Exception as e:  # noqa: BLE001 - a pair that does not splice stays out
                    print(f"# {slot} on {name}: {e}", file=sys.stderr)
                    continue
                path = out_dir / "Scripts" / "rnd" / f"{slot}_on_{name}.cmb"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data_cmb)
                sx, sy = boss_square if boss_square is not None else (0, 0)
                bits = 0 if slot in OWN_GOAL else goal_bits(boss, boss_square)  # (0: the slot's own goal)
                pair_rows.append(f'    {{"{slot}", "{name}", {bits}, {sx}, {sy}}},')
            if rd_villages:
                # (a Radiant Dawn map's village spots, for the port's spot table: map_rnd_villages.inc)
                for x, y in villages.rd_map_spots(map_cmp, por_files, dispos, vil_source):
                    rd_village_rows.append(f'    {{"{name}", {x}, {y}}},')
    (out_dir / "zmap" / "rnd").mkdir(parents=True, exist_ok=True)
    (out_dir / "zmap" / "rnd" / "sources.txt").write_bytes(("\n".join(made_from) + "\n").encode())
    (out_dir / "rd_village_spots.inc").write_bytes(("\n".join(rd_village_rows) + "\n").encode())
    return map_rows, pair_rows


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[-3].strip())
        return 2
    rd = None if argv[1] == "-" else Path(argv[1])
    map_rows, pair_rows = build_all(Path(argv[0]), rd, Path(argv[2]))
    print("// kBorrowMaps")
    print("\n".join(map_rows))
    print("// kBorrowPairs")
    print("\n".join(pair_rows))
    print("// kDefendTurns")
    print("\n".join(defend_rows(Path(argv[0]), rd)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
