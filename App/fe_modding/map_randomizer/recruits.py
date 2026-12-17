"""Recruit Chapters for the FE9 PC Port's map randomizer: enemies who join by a talk come in another chapter.

The six enemies of Path of Radiance a talk brings over (``RECRUITS``: Ilyana, Zihark, Makalov, Devdan, Tauroneo,
Haar) can each stand among another chapter's enemies, a few chapters from their own (the port picks the chapter from
the seed, within the range set: port/replace/map_randomizer.cpp, Recruit Chapters). There they are an enemy as at
home, and the same talks bring them over: every story chapter's script carries every recruit's talks (``talk_block``),
each switched off by its flag (``rnd_rc_<name>``) but the one of the recruit the port placed there. Ike can always
talk to them too (the first of their own talks plays). The talks' text stays in the recruit's own chapter's message
file, which the port loads beside the chapter's.

    python -m fe_modding.map_randomizer.recruits POR_FILES OUT

writes ``OUT/Scripts/rnd/<script>_rc.cmb`` for every story chapter (its own script with the talks), adds the talks to
every script already in ``OUT/Scripts/rnd`` (the goal, village and shuffle variants), and prints the port's
``kRecruits`` rows (map_rnd_recruits.inc).
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from fe_modding.formats import dispo
from fe_modding.formats.cmb import compile_source, decompile, read_cmb, write_cmb
from fe_modding.formats.cmb.source_tools import function_spans
from fe_modding.map_randomizer import rd_maps, shuffle

#: The enemies who join by a talk: their person and their own chapter's script
RECRUITS: tuple[tuple[str, str], ...] = (
    ("PID_ELAICE", "C09"),     # Ilyana, Chapter 8
    ("PID_ZIHARK", "C12"),     # Chapter 11
    ("PID_MAKAROV", "C15"),    # Makalov, Chapter 14
    ("PID_DALAHOWE", "C17"),   # Devdan, Chapter 16
    ("PID_TAURONEO", "C22"),   # Chapter 21
    ("PID_HAAR", "C24"),       # Chapter 23
)
#: The story chapters' scripts (C02 .. C31: Chapter 1 .. the last)
STORY = tuple(f"C{n:02d}" for n in range(2, 32))
RANKS = ("n", "h", "m")


@dataclass(frozen=True)
class Talk:
    first: str   # the one who starts it
    second: str
    key: str     # its message


def flag(pid: str) -> str:
    return "rnd_rc_" + pid[4:].lower()


def talks(por_files: Path, pid: str, script: str) -> list[Talk]:
    """The recruit's own talks in its own chapter (a talk that names a helper: the helper's message argument), and
    one with Ike if none is his."""
    source = shuffle._source(por_files, script)[1]
    lines = source.splitlines()
    out = []
    for span in function_spans(source):
        decos = " ".join(lines[d - 1] for d in span.decorator_lines)
        m = re.search(r'@on_talk\(pid1="([^"]+)", pid2="([^"]+)"', decos)
        if not m or pid not in m.groups():
            continue
        body = "\n".join(lines[span.def_line:span.last_line])
        key = re.search(r'"(MS_[^"]+)"', body)
        if key:
            out.append(Talk(m.group(1), m.group(2), key.group(1)))
    if out and not any("PID_IKE" in (t.first, t.second) for t in out):
        out.append(Talk("PID_IKE", pid, out[0].key))
    return out


def talk_block(por_files: Path, skip: str = "") -> tuple[list[str], str]:
    """Every recruit's talks (but those of the chapter ``skip``'s own recruits): ``(flags to register, text)``."""
    flags, text = [], ["", "", "# the map randomizer's Recruit Chapters: each recruit's talks (the port switches all off",
                       "# but those of a recruit it placed in this chapter)"]
    for pid, home in RECRUITS:
        if home == skip:
            continue
        f = flag(pid)
        flags.append(f)
        for k, t in enumerate(talks(por_files, pid, home)):
            text += [f'@on_talk(pid1="{t.first}", pid2="{t.second}", flag=0, name="{f}")', f"def {f}_{k}():",
                     "    BGMQuietOn(0)", f'    TalkEvent("{t.key}")', "    BGMQuietOff(0)",
                     f'    UnitTransferToForceByPID("{pid}", 0)', f'    set("{f}")', ""]
    return flags, "\n".join(text) + "\n"


def with_talks(source: str, flags: list[str], block: str) -> str:
    """``source`` with the talks and their flags registered in its Startup."""
    if "# the map randomizer's Recruit Chapters" in source:
        return source
    lines = source.splitlines()
    at = next((i for i, ln in enumerate(lines) if ln.startswith("def Startup(")), None)
    if at is None:
        raise ValueError("no Startup")
    lines[at + 1:at + 1] = [f'    regist("{f}")' for f in flags]
    return "\n".join(lines).rstrip("\n") + "\n" + block


def script_with_talks(data: bytes, name: str, por_files: Path, home: str) -> bytes:
    raw = read_cmb(data)
    source = decompile(raw, name)[0]
    flags, block = talk_block(por_files, skip=home)
    return write_cmb(compile_source(with_talks(source, flags, block), base=raw).script)


# ---- the port's table


def _c(text) -> str:
    return f'"{text}"' if isinstance(text, str) and text else "nullptr"


def recruit_rows(por_files: Path) -> list[str]:
    """kRecruits: per recruit, its own chapter (the script's number) and, per difficulty, its class, level, items and skills."""
    F = dispo.FIELD
    chapters = shuffle._chapters(por_files)
    rows = []
    for pid, home in RECRUITS:
        record = chapters[home]
        files = rd_maps._sections(por_files, record.map_name)
        per_rank = []
        for r in RANKS:
            unit = next((u for rank in (r, "c") for _n, us in files.get(rank, {}).items() for u in us
                         if u[F["pid"]] == pid and u[F["faction"]] == 1), None)
            if unit is None:
                raise ValueError(f"{pid}: not in {record.map_name} ({r})")
            items = ", ".join(_c(unit[F[f"item{k}"]]) for k in range(8))
            skills = ", ".join(_c(unit[F[f"skill{k}"]]) for k in range(5))
            per_rank.append(f'{{{_c(unit[F["jid"]])}, {unit[F["level"]]}, {{{items}}}, {{{skills}}}}}')
        number = int(home[1:])  # (the port's chapter number: the script's, C01 the Prologue)
        rows.append(f'    {{"{pid}", "{home}", {number}, "{flag(pid)}", {{{", ".join(per_rank)}}}}},')
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-5].strip())
        return 2
    por, out = Path(argv[0]), Path(argv[1])
    homes = {home for _p, home in RECRUITS}
    folder = out / "Scripts" / "rnd"
    folder.mkdir(parents=True, exist_ok=True)
    done = 0
    for path in sorted(folder.glob("*.cmb")):
        if path.stem.endswith("_rc"):
            continue
        slot = path.stem[:3]
        try:
            path.write_bytes(script_with_talks(path.read_bytes(), path.name, por, slot if slot in homes else ""))
            done += 1
        except Exception as e:  # noqa: BLE001 - a script that does not take them stays as it was
            print(f"# {path.name}: {e}", file=sys.stderr)
    for script in STORY:
        disc = por / "Scripts" / f"{script}.cmb"
        if not disc.exists():
            continue
        try:
            (folder / f"{script}_rc.cmb").write_bytes(
                script_with_talks(disc.read_bytes(), disc.name, por, script if script in homes else ""))
        except Exception as e:  # noqa: BLE001
            print(f"# {script}: {e}", file=sys.stderr)
    print(f"// {done} variant scripts with the talks", file=sys.stderr)
    print("// kRecruits")
    print("\n".join(recruit_rows(por)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
