"""The FE9 PC Port map randomizer's bosses (Map feature 5, "Bosses").

A chapter's boss can be another boss: another chapter's boss of Path of Radiance, or, with a Radiant Dawn disc
set on the port's launcher, one of Radiant Dawn's enemy commanders. The boss keeps its character id, so the
chapter's script (its death and battle triggers, a boss-kill goal) works as it is; for the chapter, the port
gives that id's record the new boss's name, portrait and class line (at the old boss's tier), with bases that
keep the old boss's stat totals. The boss's battle and death talks become the new boss's own (a Path of Radiance
boss: the talks of its chapter) or, for a Radiant Dawn boss, a short line in its portrait's voice.

This module makes the tables of ``replace/map_randomizer.cpp`` (``kBossSlots``, ``kPorDonors``, ``kRdBosses``)
and the Radiant Dawn portraits: ``Face/RD_<NAME>.cms``, Radiant Dawn's small portrait with its large body image
left out (Path of Radiance's small portrait is the same set of images: the 192x128 cut-in, six mouth frames,
three frames of each eye and the 64x64 menu face), which the port rebuilds from the player's Radiant Dawn disc
(``res/builtin/rd-maps.fe9patch``)::

    python -m fe_modding.map_randomizer.bosses POR_FILES RD_FILES OUT
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from ..formats import dispo, fe8data, fe10_faces, lz10, message, pak, tpl
from . import rd_maps, shuffle

F = dispo.FIELD

# The chapters whose bosses may change, and who may stand in for one: every commander of the Normal enemies (a
# chapter can have two: 10's Nedata, 20's Naesala, 31's Ashnard on foot and on his dragon). Left out: the
# Prologue (Greil's sparring, Bolle who joins) and Chapter 16 (no boss). A boss who joins (Oliver, Shiharam) is
# himself again once he does (the port puts his record back).
SLOT_CHAPTERS = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
                 29, 30, 31)
# A boss's battle and death talk keys, when they are not MS_<nn>_BT / MS_<nn>_DIE (a second boss's, the story's own)
TALK_KEYS = {"PID_NEDATA": ("MS_10_01_BT", "MS_10_01_DIE"),
             "PID_NAESALA": ("MS_20_BT_NAESALA", "MS_20_DIE_NAESALA"),
             "PID_BLACKKNIGHT": ("MS_29_BT_IKE", "MS_29_DIE_IKE"),
             "PID_ASHNARD": ("MS_31_BT", "MS_31_DIE_1"),
             "PID_ASHNARD2": ("MS_31_BT", "MS_31_DIE_2")}
# Radiant Dawn's enemy commanders who are nobody else (no Path of Radiance character, none who joins).
RD_BOSSES = ("ISAIYA", "BONARD", "WAZECACA", "DZUR", "ZEFFREN", "YEARDLEY", "MARJO", "TASHJORIA", "RUDBECK",
             "NOSE", "ROMMITANA", "ITOTS", "BEJONA", "KAZISA", "LOMBROSO", "RUBALE", "GORAN", "YUMA", "CAHITALENO",
             "NUMIDA", "ZAITAN", "JELD", "SIDIAU", "LEKAIN", "HETZEL", "IZCA", "VALTELOME", "HELL", "DEATH",
             "KEZHDA")
# A laguz's two forms: (untransformed, transformed); a transformed role class gives both.
LAGUZ_FORMS = {"JID_CAT": ("JID_BEAST_C", "JID_CAT"), "JID_TIGER": ("JID_BEAST_T", "JID_TIGER"),
               "JID_CROW": ("JID_BIRD_C", "JID_CROW"), "JID_HAWK": ("JID_BIRD_HA", "JID_HAWK"),
               "JID_REDDRAGON": ("JID_DRAGON_R", "JID_REDDRAGON")}
_LAGUZ_CLASS = {j for pair in LAGUZ_FORMS.values() for j in pair}


class BossError(ValueError):
    pass


@dataclass(frozen=True)
class PorBoss:
    chapter: int
    pid: str
    classes: tuple[str, str]  # (unpromoted, promoted) or a laguz's (untransformed, transformed)
    tier: int  # which of the two the boss is
    laguz: bool
    battle: str  # its battle talk's key (MS_<nn>_BT; with _<who> for the one with that character)
    death: str   # its death talk's key


@dataclass(frozen=True)
class RdBoss:
    name: str  # "JELD": FID_RD_JELD, MPID_RD_JELD, Face/RD_JELD.cms
    english: str
    classes: tuple[str, str]
    laguz: bool
    left_eye: tuple[int, int]
    right_eye: tuple[int, int]
    mouth: tuple[int, int]


def _is_laguz(classes: dict, jid: str) -> bool:
    c = classes.get(jid)
    return jid in _LAGUZ_CLASS or (c is not None and "SID_ANIMALIZE" in (c.skills or []))


def _class_line(classes: dict, jid: str) -> tuple[tuple[str, str], int]:
    if jid in _LAGUZ_CLASS:
        for pair in LAGUZ_FORMS.values():
            if jid in pair:
                return pair, pair.index(jid)
    c = classes[jid]
    other = c.promotes_to if c.promotes_to in classes else jid
    if _is_laguz(classes, jid):
        # a laguz's own line (Naesala's, Ena's): the untransformed form is the JID_BEAST_/BIRD_/DRAGON_ one
        untransformed = re.match(r"JID_(BEAST|BIRD|DRAGON)_", jid) is not None
        return ((jid, other), 0) if untransformed else ((other, jid), 1)
    promoted = "SID_HIGHER" in (c.skills or [])
    return ((other, jid), 1) if promoted else ((jid, other), 0)


def por_bosses(por_files: Path) -> list[PorBoss]:
    """Each slot chapter's bosses: its chapter's commanders of the Normal enemies, in the order its groups list them."""
    data = (por_files / "FE8Data.bin").read_bytes()
    classes = {c.jid: c for c in fe8data.read_fe8data(data).classes}
    out = []
    for n in SLOT_CHAPTERS:
        raw = lz10.decompress((por_files / "zmap" / f"bmap{n:02d}" / "dispos.cmp").read_bytes())
        found = []
        for e in pak.read_pak_entries(raw):
            if not e.name.endswith("_n.bin"):
                continue
            for s in dispo.parse_dispo(pak.read_pak_file_content(raw, e)).sections:
                if s.is_link:
                    continue
                for u in s.units:
                    if u[F["faction"]] == 1 and u[F["flags"]] & 4 and u[F["pid"]] not in {f[F["pid"]] for f in found}:
                        found.append(u)
        if not found:
            raise BossError(f"Chapter {n} has no boss")
        keys = {m.speaker for m in message.read_messages_path(por_files / "Mess" / f"c{n:02d}.m")}
        for boss in found:
            battle, death = TALK_KEYS.get(boss[F["pid"]], (f"MS_{n:02d}_BT", f"MS_{n:02d}_DIE"))
            if battle not in keys or death not in keys:
                raise BossError(f"Chapter {n}'s boss {boss[F['pid']]} has no talks {battle}/{death}")
            line, tier = _class_line(classes, boss[F["jid"]])
            out.append(PorBoss(n, boss[F["pid"]], line, tier, _is_laguz(classes, boss[F["jid"]]), battle, death))
    return out


def _rd_classes(jid: str) -> tuple[tuple[str, str], bool]:
    role = rd_maps.RD_ROLES.get(jid)
    if role is None:
        raise BossError(f"No Path of Radiance class for {jid}")
    if role[0] == "JID_PRIEST":
        role = ("JID_BISHOP", "JID_BISHOP")  # a boss that fights: light magic (a Priest has only staves)
    if role[1] in LAGUZ_FORMS:
        return LAGUZ_FORMS[role[1]], True
    return role, False


def rd_bosses(rd_files: Path) -> list[RdBoss]:
    faces = {f.fid: f for f in fe10_faces.read_face_data((rd_files / "Face" / "facedata.bin").read_bytes())}
    names = {m.speaker: m.text for m in message.read_messages_path(rd_files / "Mess" / "e_common.m")}
    jids = {}
    for d in sorted((rd_files / "zmap").glob("bmap*")):
        for rank in "cn":
            p = d / f"dispos_{rank}.bin"
            if not p.exists():
                continue
            for s in dispo.parse_dispo(p.read_bytes()).sections:
                if s.is_link:
                    continue
                for u in s.units:
                    pid = u[F["pid"]]
                    if u[F["faction"]] == 1 and isinstance(pid, str):
                        jids.setdefault(pid[4:], u[F["jid"]])
    out = []
    for name in RD_BOSSES:
        f = faces[f"FID_{name}"]
        ox, oy = f.cut_in_origin
        line, laguz = _rd_classes(jids[name])
        english = names[f"MPID_{name}"]
        if not re.fullmatch(r"[A-Za-z' .-]{1,20}", english):
            raise BossError(f"Odd name for {name}: {english!r}")
        out.append(RdBoss(name, english, line, laguz, (f.eye_a[0] - ox, f.eye_a[1] - oy),
                          (f.eye_b[0] - ox, f.eye_b[1] - oy), (f.mouth[0] - ox, f.mouth[1] - oy)))
    return out


def por_face(rd_cms: bytes) -> bytes:
    """A Radiant Dawn small portrait (LZ10 TPL: cut-in, body, 6 mouths, 3+3 eyes, menu face) as Path of
    Radiance's (the same without the body)."""
    data = lz10.decompress(rd_cms)
    if tpl.struct.unpack(">I", data[4:8])[0] != 15:
        raise BossError("Not a 15-image Radiant Dawn portrait")
    return lz10.compress(tpl.select_images(data, [0] + list(range(2, 15))))


def _c(s: str) -> str:
    return '"' + s + '"'


def cpp_rows(por: list[PorBoss], rd: list[RdBoss]) -> str:
    lines = ["// kBosses: {chapter, pid, unpromoted, promoted, tier, laguz, battle talk, death talk}"]
    for b in por:
        lines.append(f"    {{{b.chapter}, {_c(b.pid)}, {_c(b.classes[0])}, {_c(b.classes[1])}, {b.tier}, "
                     f"{int(b.laguz)}, {_c(b.battle)}, {_c(b.death)}}},")
    lines.append("// kRdBosses: {name, English name, unpromoted, promoted, laguz, left eye, right eye, mouth}")
    for b in rd:
        lines.append(f"    {{{_c(b.name)}, {_c(b.english)}, {_c(b.classes[0])}, {_c(b.classes[1])}, "
                     f"{int(b.laguz)}, {b.left_eye[0]}, {b.left_eye[1]}, {b.right_eye[0]}, {b.right_eye[1]}, "
                     f"{b.mouth[0]}, {b.mouth[1]}}},")
    return "\n".join(lines)


def build_all(por_files: Path, rd_files: Path, out_dir: Path) -> str:
    por = por_bosses(por_files)
    rd = rd_bosses(rd_files)
    face_dir = out_dir / "Face"
    face_dir.mkdir(parents=True, exist_ok=True)
    faces = {f.fid: f for f in fe10_faces.read_face_data((rd_files / "Face" / "facedata.bin").read_bytes())}
    for b in rd:
        src = (rd_files / "Face" / faces[f"FID_{b.name}"].filename).read_bytes()
        (face_dir / f"RD_{b.name}.cms").write_bytes(por_face(src))
    return cpp_rows(por, rd)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    print(build_all(Path(argv[0]), Path(argv[1]), Path(argv[2])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
