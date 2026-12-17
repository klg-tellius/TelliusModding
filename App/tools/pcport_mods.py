"""Export content packs as FE9 PC Port mods (G:/Git/FE9-PC-Port, docs/modding.md).

Each pack is planned in memory against a clean extracted disc (nothing is installed); the files the plan changes
become the mod's ``overlay/``. ``sys/main.dol`` is left out: the port runs the decompiled code, not the disc's, so
a ``game_code.patch`` does nothing there (see research/PCPORT_CONTENT_PLAN.md for what replaces each one). The
port's mods replace whole files, so packs that touch the same file (system.cmp, icon.tpl, FE8Anim.bin...) cannot
be stacked as separate mods: ``--combined`` also writes one mod with every pack, planned one after another.

    python -m tools.pcport_mods --out G:/ROM/pcport_mods [--region GFEE01] [--combined] [pack.tcontent ...]
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from fe_modding.content import install as I
from fe_modding.content import ops as O
from fe_modding.content.pack import read_pack
from tools.ingame_checks.core import BASES
from tools.session_playtest.harness import WorkProject

PACK_DIR = Path("G:/ROM/por_work/Test")
PACKS = ["ballista.tcontent", "dark-classes.tcontent", "dark-tomes.tcontent", "laguz-human-attack.tcontent",
         "laguz-strikes.tcontent", "laguz-weapons/laguz-items.tcontent", "laguz-weapons/martial-arts.tcontent",
         "laguz-weapons/rd-bowguns.tcontent", "laguz-weapons/rd-knives.tcontent", "series-weapons.tcontent",
         "summoner.tcontent"]
SKIPPED_FILES = {"sys/main.dol", "sys/boot.bin", "sys/bi2.bin", "sys/apploader.img"}
WORK = Path("G:/ROM/tellius_test/pcport")


def plan_pack(project, pack, state=None):
    """Plan ``pack`` (continuing ``state``); conflicts with an earlier pack keep the earlier one."""
    resolutions: dict[str, str] = {}
    for _ in range(6):
        fresh = O.State(project) if state is None else _copy_state(state)
        plan = I.prepare(project, pack, resolutions, state=fresh)
        new = {c.op.target: "skip" for c in plan.conflicts if c.op.target not in resolutions}
        full = {item.op.spec.get("key") for item in plan.items
                if item.op.kind == "icon.from_disc" and "icon number" in item.message}
        if full:      # every icon number taken (one byte): those items keep the icon of the item they copy
            pack = _without_icons(pack, full)
            print(f"   {pack.id}: no icon number left for {sorted(full)}; they keep their copied item's icon")
            continue
        if not new:
            return plan, fresh
        resolutions.update(new)
    return plan, fresh


def _without_icons(pack, keys: set):
    import dataclasses
    ops = []
    for op in pack.ops:
        if op.get("kind") in ("icon.from_disc", "icon.add") and op.get("key") in keys:
            continue
        fields = op.get("fields")
        if isinstance(fields, dict) and str(fields.get("icon", "")).removeprefix("@icon:") in keys:
            op = {**op, "fields": {k: v for k, v in fields.items() if k != "icon"}}
        ops.append(op)
    return dataclasses.replace(pack, ops=ops)


def _copy_state(state):
    """A copy whose file dicts can change on their own (the bytes are shared: they are never changed in place)."""
    import copy
    fork = copy.copy(state)
    fork.before, fork.current = dict(state.before), dict(state.current)
    fork.allocations = {}
    fork.reserved = {kind: set(numbers) | {a["number"] for a in state.allocations.values() if a["kind"] == kind}
                     for kind, numbers in state.reserved.items()}
    for allocation in state.allocations.values():
        fork.reserved.setdefault(allocation["kind"], set()).add(allocation["number"])
    return fork


def disc_files(changes: dict, base: Path, patches=()) -> tuple[dict[str, bytes], list[str]]:
    """The changed files at their paths under the disc's ``files/`` (the port's overlay paths), main.dol and the
    other ``sys/`` files left out, with ``system.cmp`` rebuilt: the game reads FE8Data.bin, FE8Anim.bin,
    mess/common.m... from the copies bundled there (ModProject.sync_system_archive does the same for a build)."""
    from fe_modding.formats import lz10, pak
    out: dict[str, bytes] = {}
    for rel, change in changes.items():
        after = change[1] if isinstance(change, tuple) else change
        rel = rel.replace("\\", "/")
        if after is None or rel in SKIPPED_FILES or rel.startswith("sys/"):
            continue
        out[rel.removeprefix("files/")] = after
    weapons, skills, notes = port_rules(out, base, set(patches))
    if weapons:
        out["weapons.json"] = (json.dumps(weapons, indent=1) + "\n").encode()
    if skills:
        out["skills.json"] = (json.dumps(skills, indent=1) + "\n").encode()
    out.update(pack_system(out, base))
    return out, notes


def pack_system(out: dict[str, bytes], base: Path) -> dict[str, bytes]:
    from fe_modding.formats import lz10, pak
    archive = base / "files" / "system.cmp"
    if archive.is_file() and "system.cmp" not in out:
        unpacked = lz10.decompress(archive.read_bytes())
        entries = pak.read_pak_entries(unpacked)
        by_lower = {rel.lower(): data for rel, data in out.items()}
        files, changed = [], False
        for entry in entries:
            content = pak.read_pak_file_content(unpacked, entry)
            new = by_lower.get(entry.name.replace("\\", "/").lower())
            if new is not None and new != content:
                content, changed = new, True
            files.append((entry.name, content))
        if changed:
            return {"system.cmp": lz10.compress(pak.pack_pak(files, [entry.reserved for entry in entries]))}
    return {}


# -- what the port's weapons.json / skills.json do in place of a pack's main.dol patch -----------------------------
#: Dark tomes: their own weapon type and rank (the port's weapons.json), instead of thunder + eqA / SID_EQ_A,
#: which only the app's item-rules main.dol hook enforces.
DARK_TOMES = ["IID_WORM", "IID_CARREAU", "IID_RUIN", "IID_FENRIR", "IID_VERRINE", "IID_BALBERITH", "IID_FLUX",
              "IID_NOSFERATU"]
DARK_TYPE = {"tag": "dark", "name": "Dark", "like": "thunder", "own_rank": True,
             "ranks": {"JID_DARKMAGE": "D", "JID_DARKSAGE": "C"}}
#: Knife ranks (weapon.knife_rank): knives become an own-rank type; classes with SID_EQUIPKNIFE get a rank.
KNIFE_TAG = "dagger"
KNIFE_PEOPLE = {"PID_SOTHE": "D", "PID_VOKE": "A"}
#: Gauntlets (weapon.strike_skill): an own-rank type the Brawler line wields with the laguz claw motions.
GAUNTLETS = ["IID_IRONGAUNTLET", "IID_STEELGAUNTLET", "IID_SILVERGAUNTLET", "IID_KILLERKNUCKLE"]
FIST_TYPE = {"tag": "fist", "name": "Fist", "like": "knife", "own_rank": True, "animation": "claw",
             "ranks": {"JID_BRAWLER": "E", "JID_GRAPPLER": "C"}}
#: Item property tokens of the app's main.dol patches, as the port's skills.json item parts
#: (docs/skills.md; no_counter, proc_foe_hp and proc_backfire need the port's P2/P3 change).
TOKEN_PARTS = {
    "sleephit": [{"effect": "inflict_status", "status": "sleep", "chance": 100}],
    "nocounter": [{"effect": "no_counter", "when": "initiating"}],
    "eclipse": [{"effect": "proc_foe_hp", "percent": 50, "chance": 100}],
    "devil": [{"effect": "proc_backfire", "chance": 31, "chance_stat": "luck", "chance_divisor": -1}],
}
#: weapon.nostr: the game's own "sh" trait (ballistae, the cards) already leaves Strength/Magic out of attack.
NOSTR_TRAIT = "sh"
#: weapon.series 'anyone' (Radiant Dawn's cards): a weapons.json type every unit can wield (port P4).
CARD_TYPE = {"tag": "card", "name": "Card", "like": "rod", "anyone": True}
#: laguz.items: Olivi Grass adds half the gauge (Radiant Dawn's; the port's gauge is 0-20), the Laguz Gem
#: transforms and keeps the form for the chapter (skills.json item "use" blocks, port P7).
LAGUZ_ITEM_USES = [{"iid": "IID_OLIVI", "use": {"gauge": 10}},
                   {"iid": "IID_CHANGEGEM", "use": {"transform": True, "fixed": "chapter"}}]


def summon_uses() -> list[dict]:
    """unit.summon: each Summon item calls its Phantom (skills.json item "use" blocks, port P8)."""
    from fe_modding.game_code import summon as S
    out = []
    for k in S.KINDS:
        block = {"pid": k.person, "class": k.job, "promoted_class": k.promoted_job,
                 "items": [k.weapon] if k.weapon else []}
        if k.promoted_extra:
            block["promoted_items"] = [k.promoted_extra]
        out.append({"iid": k.item, "use": {"needs_skill": "SID_EVILEYE", "summon": block}})
    return out


def _retag(data: bytes, iid: str, tag: str, drop_props=(), attack=True) -> bytes:
    from fe_modding.formats import fe8data as F
    item = next((i for i in F.read_fe8data(data).items if i.iid == iid), None)
    if item is None:
        return data
    off = F.table_start(data, "item") + item.index * F.ITEM_RECORD_SIZE
    data = F._patch_item_pointer(data, off + 0x0C, tag, append=True)
    if attack:
        data = F._patch_item_pointer(data, off + 0x10, tag, append=True)
    if drop_props:
        kept = [p for p in F.read_fe8data(data).items[item.index].properties if p and p not in drop_props]
        data = F.patch_item_field(data, item.index, "properties", kept)
    return data


def _set_props(data: bytes, index: int, props: list) -> bytes:
    from fe_modding.formats import fe8data as F
    return F.patch_item_field(data, index, "properties", props)


def port_rules(files: dict[str, bytes], base: Path, patches=frozenset()) -> tuple[dict, dict, list[str]]:
    """Edit ``files``' FE8Data.bin for the port's weapon types; returns (weapons.json, skills.json, notes).
    ``patches``: the game_code.patch ids of the packs, for the ones the port's JSON files take over."""
    from fe_modding.formats import fe8data as F
    data = files.get("FE8Data.bin")
    if data is None:
        return {}, {}, []
    fe8 = F.read_fe8data(data)
    iids = {i.iid for i in fe8.items}
    types, items, notes = [], [], []
    if "IID_WORM" in iids:
        for iid in DARK_TOMES:
            data = _retag(data, iid, "dark")
        types.append(DARK_TYPE)
        notes.append("Dark tomes are weapons.json's own type 'dark' (rank D Dark Mage, C Dark Sage).")
    if "IID_BRONZEKNIFE" in iids or "IID_BEASTKILLER" in iids:
        knives = [i.iid for i in F.read_fe8data(data).items if i.weapon_type == "knife"]
        for iid in knives:
            data = _retag(data, iid, KNIFE_TAG)
        ranks = {}
        for c in F.read_fe8data(data).classes:
            if "SID_EQUIPKNIFE" in c.skills:
                ranks[c.jid] = "C" if "SID_HIGHER" in c.skills else "E"
        for c in F.read_fe8data(data).characters:
            if c.pid in KNIFE_PEOPLE:
                ranks[c.pid] = KNIFE_PEOPLE[c.pid]
        types.append({"tag": KNIFE_TAG, "name": "Knife", "like": "knife", "own_rank": True, "ranks": ranks})
        notes.append(f"Knives ({len(knives)}) are weapons.json's own-rank type '{KNIFE_TAG}': the classes with "
                     "SID_EQUIPKNIFE start at E (C promoted), Sothe D, Volke A.")
    if "IID_IRONGAUNTLET" in iids:
        for iid in GAUNTLETS:
            data = _retag(data, iid, "fist", drop_props=("fang",))
        types.append(FIST_TYPE)
        notes.append("Gauntlets are weapons.json's own-rank type 'fist' (Brawler E, Grappler C), laguz claw motions.")
    # the code patches' item tokens: the game's sh trait, skills.json item parts, the card type
    found: dict[str, list[str]] = {}
    cards = []
    for item in F.read_fe8data(data).items:
        props = [p for p in item.properties if p]
        tokens = [t for t in props if t in TOKEN_PARTS or t in ("nostr", "anyone")]
        if not tokens:
            continue
        for t in tokens:
            found.setdefault(t, []).append(item.iid)
        parts = [part for t in tokens if t in TOKEN_PARTS for part in TOKEN_PARTS[t]]
        if parts:
            items.append({"iid": item.iid, "parts": parts})
        if "anyone" in tokens:
            cards.append(item.iid)
        if "nostr" in tokens:
            props = [NOSTR_TRAIT if t == "nostr" else t for t in props]
            props = list(dict.fromkeys(props))
            data = _set_props(data, item.index, props)
    for iid in cards:
        data = _retag(data, iid, CARD_TYPE["tag"], drop_props=("anyone",), attack=False)
    if cards:
        types.append(CARD_TYPE)
        notes.append(f"Cards ({', '.join(cards)}) are weapons.json's type 'card' that anyone can wield (port P4).")
    if found.get("nostr"):
        notes.append(f"Bowguns ({len(found['nostr'])}) take the game's own 'sh' trait: damage from Might alone.")
    if found.get("sleephit"):
        notes.append("Sleep weapons put the foe to sleep after the battle (skills.json inflict_status), "
                     "not on each hit as the main.dol patch does.")
    for token, words in (("nocounter", "the foe can't strike back (skills.json no_counter, port P2)"),
                         ("eclipse", "the blow takes half the foe's HP (proc_foe_hp, port P3)"),
                         ("devil", "31 - Luck % chance the blow hurts the wielder (proc_backfire, port P3)")):
        if found.get(token):
            notes.append(f"{', '.join(found[token])}: {words}.")
    iids = {i.iid for i in F.read_fe8data(data).items}
    if "laguz.items" in patches:
        uses = [u for u in LAGUZ_ITEM_USES if u["iid"] in iids]
        items += uses
        if uses:
            notes.append("Olivi Grass and the Laguz Gem are usable (skills.json item use blocks, port P7).")
    if "unit.summon" in patches:
        uses = [u for u in summon_uses() if u["iid"] in iids]
        items += uses
        if uses:
            notes.append(f"Summon items ({len(uses)}) call their Phantom (skills.json item use blocks, port P8); "
                         "Phantom weapons keep the 'bound' trait (port P6).")
    files["FE8Data.bin"] = data
    weapons = {"format": 1, "types": types} if types else {}
    if "laguz.untransformed_attack" in patches:
        weapons.setdefault("format", 1)
        weapons["laguz_strike_untransformed"] = True
        notes.append("Laguz attack in human form with their strike (weapons.json laguz_strike_untransformed, port P5).")
    skills = {"format": 1, "skills": [], "items": items} if items else {}
    return weapons, skills, notes


def write_mod(root: Path, mod_id: str, name: str, version: str, description: str, region: str,
              files: dict[str, bytes], notes: list[str]) -> list[str]:
    if root.exists():
        shutil.rmtree(root)
    overlay = root / "overlay"
    written = []
    for rel, data in sorted(files.items()):
        path = overlay / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written.append(rel)
    meta = {"id": f"tellius.{mod_id}", "name": name, "version": version, "author": "klg-tellius",
            "description": description, "game": region}
    (root / "mod.json").write_bytes((json.dumps(meta, indent=2, ensure_ascii=False) + "\n").encode())
    if notes:
        (root / "README.txt").write_bytes(("\n".join(notes) + "\n").encode())
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--region", default="GFEE01")
    ap.add_argument("--combined", action="store_true")
    ap.add_argument("--combined-only", action="store_true", help="only the combined mod (implies --combined)")
    ap.add_argument("packs", nargs="*")
    args = ap.parse_args(argv)
    args.combined = args.combined or args.combined_only
    work = WorkProject(BASES[args.region], WORK / f"work_{args.region}", args.region)
    project = work.project
    paths = [Path(p) for p in args.packs] or [PACK_DIR / p for p in PACKS]
    report = {}
    combined_state = None
    combined_notes = []
    combined_code: list[str] = []
    for path in paths:
        pack = read_pack(path.read_bytes())
        code = [op.get("id") for op in pack.ops if op.get("kind") == "game_code.patch"]
        if args.combined_only:
            plan_c, combined_state = plan_pack(project, pack, combined_state)
            combined_code += code
            combined_notes.append(f"- {pack.title} ({pack.id} {pack.version})"
                                  + (f": code patches left out {code}" if code else ""))
            if plan_c.problems:
                combined_notes.append(f"  problems: {plan_c.problems}")
            report.setdefault("_combined", {"packs": []})["packs"].append(pack.id)
            continue
        plan, _state = plan_pack(project, pack)
        lines = [item.line() for item in plan.items if item.status not in (O.ADD, O.CHANGE, O.SKIP)]
        notes = [f"{pack.title} (content pack {pack.id} {pack.version}), exported for the FE9 PC Port."]
        if code:
            notes.append("main.dol code patches left out (the port does not run the disc's code): " + ", ".join(code))
        if plan.problems:
            notes.append("Problems: " + "; ".join(plan.problems))
        files, rule_notes = disc_files(plan.changes, BASES[args.region], code)
        written = write_mod(args.out / pack.id, pack.id, pack.title or pack.id, pack.version,
                            pack.title, args.region, files, notes + rule_notes)
        report[pack.id] = {"files": written, "code_patches": code, "problems": plan.problems, "other": lines}
        print(f"{pack.id}: {len(written)} files, code patches {code}, problems {plan.problems}", flush=True)
        for line in lines:
            print("   ", line)
        if args.combined:
            plan_c, combined_state = plan_pack(project, pack, combined_state)
            combined_code += code
            combined_notes.append(f"- {pack.title} ({pack.id} {pack.version})"
                                  + (f": code patches left out {code}" if code else ""))
            if plan_c.problems:
                combined_notes.append(f"  problems: {plan_c.problems}")
            installed_ids = report.setdefault("_combined", {"packs": []})["packs"]
            installed_ids.append(pack.id)
    if args.combined and combined_state is not None:
        files, rule_notes = disc_files(combined_state.changes(), BASES[args.region], combined_code)
        written = write_mod(args.out / "tellius-content", "content", "Tellius content packs", "1.0",
                            "Every Tellius content pack in one mod.", args.region, files,
                            ["Tellius content packs, exported for the FE9 PC Port:"] + combined_notes + rule_notes)
        report["_combined"]["files"] = written
        print(f"combined: {len(written)} files")
    (args.out / ("report_combined.json" if args.combined_only else "report.json")).write_bytes((json.dumps(report, indent=1) + "\n").encode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
