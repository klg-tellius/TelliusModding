"""The Prologue on another small map (Battle Map Shuffle, Radiant Dawn Maps).

The Prologue's script is its lesson: Ike and Mist walk in, Boyd comes down from the north and fights Ike, Greil joins
when Boyd falls. Its scenes put its people on set squares and walk them along set paths (``UnitSetPos``,
``UnitMoveDir``, ``UnitMovePos``), so it cannot take another chapter's battle as the other slots do
(:func:`shuffle.splice`). On a borrowed map the whole layout moves instead: one offset ``(dx, dy)``, chosen so that
every square the script uses (:data:`SQUARES`) inside the Prologue's playable grid is one a unit on foot can stand
on, inside the map's playable grid (the squares past it, where people walk in from, need only be on the map).
A map where it does not fit gets the layout squeezed onto its grid (:func:`squeezed`), onto squares a unit on
foot can all walk between: its people start closer together, each walk of its opening is a walk to where it ended,
and the squares where people stand out of the way stay past the grid (:data:`_ASIDE`). The map's units get the
Prologue's own groups (``bmap01_*``, every square moved) and the Prologue's script has every square it names moved
the same way (:func:`moved_source`).
"""
from __future__ import annotations

import re
from pathlib import Path

from fe_modding.formats import dispo, lz10, pak
from fe_modding.map_randomizer import rd_maps

#: The Prologue's map and script
MAP, SCRIPT = "bmap01", "C01"
#: A unit on foot (Ike's class)
FOOT = "JID_RANGER"
#: Every square of the Prologue's map its script uses: where its people are placed (its units), the paths its
#: opening walks them along (from those squares, in the script's order), and the squares it sends them to or looks at
SQUARES: tuple[tuple[int, int], ...] = tuple(dict.fromkeys((
    # the units: Ike (6, 7) to (3, 9), Mist (0, 7), Boyd (9, 0) to (9, 7) and (15, 13), Greil (10, 5)
    (6, 7), (3, 9), (0, 7), (9, 7), (10, 5), (15, 13),
    # Ike "4"; Mist "6666" from (0, 7); Greil "444442" from (10, 5)
    (5, 7), (1, 7), (2, 7), (3, 7), (4, 7), (9, 5), (8, 5), (7, 5), (6, 5), (5, 5), (5, 6),
    # Boyd "222224" from (9, 0), then "4224"
    (9, 0), (9, 1), (9, 2), (9, 3), (9, 4), (7, 6), (6, 7),
    # Greil "88688" from (5, 6); Mist "888688" from (4, 7)
    (5, 4), (6, 4), (6, 3), (6, 2), (4, 6), (4, 5), (4, 4), (5, 3), (5, 2),
    # Ike "2442" or "224" from (5, 7)
    (5, 8), (4, 8), (3, 8), (5, 9), (4, 9),
    # the squares it sends them to (Mist (5, 2), Boyd (1, 5), Greil (3, 6)) and looks at
    (1, 5), (3, 6), (4, 7), (5, 6), (5, 8), (6, 8),
)))


#: The Prologue map's playable grid (columns 3-12, rows 3-10): its squares past it are where people walk in from or
#: stand out of the way, which on the borrowed map need only be on the map
_BOX = (3, 13, 3, 11)


def _inside(x: int, y: int) -> bool:
    return _BOX[0] <= x < _BOX[1] and _BOX[2] <= y < _BOX[3]


class PrologueError(Exception):
    pass


def _check(ground) -> None:
    # (an unknown class stands anywhere, rd_maps.Ground.stands)
    data = getattr(ground, "data", None)
    if data is not None and FOOT not in data.classes:
        raise PrologueError(f"{FOOT} is not a class of this disc")


def offset(ground: rd_maps.Ground) -> tuple[int, int] | None:
    """The offset that puts every square of :data:`SQUARES` of the Prologue's playable grid on one a unit on foot
    can stand on (the others on the map), the one whose layout's middle is nearest the map's; None when there is
    none."""
    _check(ground)
    x0, x1, y0, y1 = ground.box
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    cx = sum(x for x, _ in SQUARES) / len(SQUARES)
    cy = sum(y for _, y in SQUARES) / len(SQUARES)
    best, best_d = None, None
    for dy in range(-ground.h, ground.h):
        for dx in range(-ground.w, ground.w):
            if not all(ground.stands(FOOT, x + dx, y + dy) if _inside(x, y) else
                       (0 <= x + dx < ground.w and 0 <= y + dy < ground.h) for x, y in SQUARES):
                continue
            d = (cx + dx - mx) ** 2 + (cy + dy - my) ** 2
            if best_d is None or d < best_d:
                best, best_d = (dx, dy), d
    return best


def _sections(por_files: Path) -> dict[str, list[tuple[str, object, list]]]:
    """The Prologue map's groups, by rank file letter: ``(name, header, units)``."""
    raw = lz10.decompress((por_files / "zmap" / MAP / "dispos.cmp").read_bytes())
    out: dict[str, list] = {}
    for e in pak.read_pak_entries(raw):
        m = re.fullmatch(r"dispos_([cnhm])\.bin", e.name)
        if m:
            doc = dispo.parse_dispo(pak.read_pak_file_content(raw, e))
            out[m.group(1)] = [(s.name, s.header, [list(u) for u in s.units]) for s in doc.sections if not s.is_link]
    return out


#: The opening's walks (``UnitMoveDirByPID``), by person and path: where each ends (on a squeezed layout each is a
#: walk to that square instead, :func:`moved_source`)
WALKS: dict[tuple[str, str], tuple[int, int]] = {
    ("PID_IKE", "4"): (5, 7), ("PID_MIST", "6666"): (4, 7), ("PID_GREIL_MAP1", "444442"): (5, 6),
    ("PID_BOLE_MAP1", "222224"): (8, 5), ("PID_BOLE_MAP1", "4224"): (6, 7), ("PID_GREIL_MAP1", "88688"): (6, 2),
    ("PID_MIST", "888688"): (5, 2), ("PID_IKE", "2442"): (3, 9), ("PID_IKE", "224"): (4, 9),
}
#: The squares its people are placed on first (their units), which a squeezed layout keeps apart
_PLACED = ((6, 7), (3, 9), (0, 7), (10, 5), (9, 7), (9, 0))
#: Boyd's walk-in: his group walks him from (9, 0) down to (9, 7) when the battle starts (DisposContinueSetMode), in
#: a straight line: the game does not walk him round anything, so a squeezed layout starts him straight above his
#: battle square, with open ground between (on it, when there is none)
_BOYD_FROM, _BOYD_TO, _BOYD_WALK = (9, 0), (9, 7), 4
#: Where it parks Boyd through the opening scene (and Greil's and Boyd's unused groups): out of sight, past the grid;
#: a squeezed layout keeps it in the map's far corner when the map has room past its grid
_PARKED = (15, 13)
#: Where its people stand out of the way: Mist and Greil watch the fight from (5, 2) and (6, 2), Boyd goes to (1, 5)
#: once beaten. All three are past the grid, where nobody can walk: Greil, once he joins, attacks every unit he can
#: reach. A squeezed layout keeps them past the map's grid, on squares they can walk to from it
_ASIDE = ((5, 2), (6, 2), (1, 5))
#: The classes that walk there (Mist, Greil, Boyd)
_ASIDE_CLASSES = ("JID_CLERIC/F", "JID_HERO_G", "JID_FIGHTER")


class Layout:
    """Where each square of the Prologue's map goes on the borrowed map: moved by one offset when the whole layout
    fits (``exact``: its walks stay as they are), else squeezed (:func:`squeezed`)."""

    def __init__(self, to, exact: bool):
        self.to, self.exact = to, exact

    def __call__(self, x: int, y: int) -> tuple[int, int]:
        return self.to(x, y)


def _reachable(ground) -> list[tuple[int, int]]:
    """The largest stretch of the playable grid a unit on foot can walk all over (its walks find their own path)."""
    x0, x1, y0, y1 = ground.box
    left = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if ground.stands(FOOT, x, y)}
    best: list[tuple[int, int]] = []
    while left:
        todo = [min(left, key=lambda q: (q[1], q[0]))]
        left.discard(todo[0])
        part = []
        while todo:
            x, y = todo.pop()
            part.append((x, y))
            for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if q in left:
                    left.discard(q)
                    todo.append(q)
        if len(part) > len(best):
            best = part
    return sorted(best, key=lambda q: (q[1], q[0]))


def _aside(ground, open_: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The squares past the map's grid that Mist, Greil and Boyd can all walk to from its open stretch."""
    seen = set(open_)
    todo = list(open_)
    while todo:
        x, y = todo.pop()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q not in seen and all(ground.walks(j, *q) for j in _ASIDE_CLASSES):
                seen.add(q)
                todo.append(q)
    return sorted((q for q in seen if not ground.inside(*q)), key=lambda q: (q[1], q[0]))


def squeezed(ground: rd_maps.Ground) -> Layout | None:
    """The Prologue's playable grid scaled onto the map's, each square to the nearest one of the largest stretch a
    unit on foot can walk all over (the squares past it, onto the grid's edge, but :data:`_ASIDE`'s, kept past it);
    the squares its people are first placed on kept apart. None on a map with too few such squares."""
    _check(ground)
    x0, x1, y0, y1 = ground.box
    open_ = _reachable(ground)
    if len(open_) < len(_PLACED):
        return None
    bx0, bx1, by0, by1 = _BOX

    def unclamped(x: int, y: int) -> tuple[float, float]:
        return x0 + (x - bx0) * (x1 - 1 - x0) / (bx1 - 1 - bx0), y0 + (y - by0) * (y1 - 1 - y0) / (by1 - 1 - by0)

    def scaled(x: int, y: int) -> tuple[float, float]:
        fx, fy = unclamped(x, y)
        return min(max(fx, x0), x1 - 1), min(max(fy, y0), y1 - 1)

    taken: set[tuple[int, int]] = set()
    memo: dict[tuple[int, int], tuple[int, int]] = {}

    def nearest(x: int, y: int, apart: bool) -> tuple[int, int]:
        fx, fy = scaled(x, y)
        pool = [q for q in open_ if not (apart and q in taken)]
        return min(pool, key=lambda q: ((q[0] - fx) ** 2 + (q[1] - fy) ** 2, q[1], q[0]))

    for sq in _PLACED:
        if sq == _BOYD_FROM:
            continue
        memo[sq] = nearest(*sq, apart=True)
        taken.add(memo[sq])
    bx, by = memo[_BOYD_TO]
    reach = set(open_)
    steps = 0
    while steps < _BOYD_WALK and (bx, by - steps - 1) in reach and (bx, by - steps - 1) not in taken:
        steps += 1
    memo[_BOYD_FROM] = (bx, by - steps)
    if x1 < ground.w and y1 < ground.h:
        memo[_PARKED] = (ground.w - 1, ground.h - 1)
    aside = [q for q in _aside(ground, open_) if q != memo.get(_PARKED)]
    for sq in _ASIDE:
        if aside:
            fx, fy = unclamped(*sq)
            memo[sq] = min(aside, key=lambda q: ((q[0] - fx) ** 2 + (q[1] - fy) ** 2, q[1], q[0]))
            aside.remove(memo[sq])

    def to(x: int, y: int) -> tuple[int, int]:
        if (x, y) not in memo:
            memo[(x, y)] = nearest(x, y, apart=False)
        return memo[(x, y)]
    return Layout(to, exact=False)


def layout(ground: rd_maps.Ground) -> Layout | None:
    """The Prologue's layout on a map: moved whole where it fits (:func:`offset`), else squeezed."""
    at = offset(ground)
    if at is not None:
        dx, dy = at
        return Layout(lambda x, y: (x + dx, y + dy), exact=True)
    return squeezed(ground)


def with_groups(por_files: Path, dispos_cmp: bytes, map_name: str, to: Layout) -> bytes:
    """The borrowed map's units (``dispos.cmp``) with the Prologue's groups added, every square moved (``to``)."""
    F = dispo.FIELD
    ours = _sections(por_files)
    raw = lz10.decompress(dispos_cmp)
    packed = []
    for e in pak.read_pak_entries(raw):
        data = pak.read_pak_file_content(raw, e)
        m = re.fullmatch(r"dispos_([cnhm])\.bin", e.name)
        if m:
            rank = m.group(1)
            doc = dispo.parse_dispo(data)
            sections = [(s.name, s.header, [list(u) for u in s.units]) for s in doc.sections if not s.is_link]
            for name, header, units in ours.get(rank, ()):
                moved = []
                for u in units:
                    u = list(u)
                    u[F["pos_x"]], u[F["pos_y"]] = to(u[F["pos_x"]], u[F["pos_y"]])
                    u[F["pos2_x"]], u[F["pos2_y"]] = to(u[F["pos2_x"]], u[F["pos2_y"]])
                    moved.append(u)
                sections.append((name, header, moved))
            data = rd_maps.build_dispos(map_name, rank, sections)
        packed.append((e.name, data))
    return lz10.compress(pak.pack_pak(packed))


#: The script's calls whose first two numbers (after a person, when there is one) are a square
_SQUARE_CALL = re.compile(r'\b(UnitSetPosDirByPID|UnitMovePosByPID|InstantFocus|Focus)\((("[^"]*", )?)(-?\d+), (-?\d+)')
#: The opening's walks
_WALK = re.compile(r'\bUnitMoveDirByPID\("([^"]+)", "([0-9UDLR]+)"\)')
#: Its "wrong way" check after Ike's moves: left of column 7 and below row 7
_WRONG_WAY = "if v2 < 7 and v3 > 7:"


def moved_source(source: str, to: Layout, map_name: str) -> str:
    """The Prologue's script on the borrowed map ``map_name`` (it loads that map), with every square it names moved
    (``to``); on a squeezed layout each walk of the opening is a walk to where it ends (:data:`WALKS`)."""
    load = f'MapLoad("{MAP}")'
    if source.count(load) != 1:
        raise PrologueError(f"the Prologue's script does not load {MAP} once")
    source = source.replace(load, f'MapLoad("{map_name}")')
    def move(m: re.Match) -> str:
        x, y = to(int(m.group(4)), int(m.group(5)))
        return f"{m.group(1)}({m.group(2)}{x}, {y}"
    out, n = _SQUARE_CALL.subn(move, source)
    if n < 9 or out.count(_WRONG_WAY) != 1:
        raise PrologueError(f"the Prologue's script is not the one this expects ({n} squares)")
    if not to.exact:
        def walk(m: re.Match) -> str:
            end = WALKS.get((m.group(1), m.group(2)))
            if end is None:
                raise PrologueError(f"a walk this does not know: {m.group(0)}")
            x, y = to(*end)
            return f'UnitMovePosByPID("{m.group(1)}", {x}, {y})'
        out = _WALK.sub(walk, out)
    wx, wy = to(7, 7)
    return out.replace(_WRONG_WAY, f"if v2 < {wx} and v3 > {wy}:")
