---
id: "modding-share-content"
title: "Share content between projects"
description: "Export items, characters and classes as a content pack, install it into another project, settle conflicts, update or remove it, and rebuild disc files with recipes"
games: ["path-of-radiance", "radiant-dawn"]
section: "modding"
article_type: "tutorial"
tags: ["Guide", "Modding app", "Content pack", "Distribution", "Items", "Effects"]
aliases: ["content pack", ".tcontent"]
status: "draft"
last_reviewed: "2026-12-03"
sources: ["telliusmodding-source"]
cms_collection: "modding"
source_path: "modding/81-share-content.md"
tutorial_kind: "task"
tutorial_track: "test-and-release"
tutorial_stage: "draft"
prerequisites: ["modding-check-project", "modding-share-a-patch"]
verification: ["source-reviewed", "app-tested", "unknown"]
---
# Share content between projects

**Route:** File → Export content pack… / Install content pack… / Installed content packs…

## What you will make

You will take a few items you made in one project (new tomes with their names, icons, effects and battle
animations), save them as a **content pack** (`.tcontent`), and install that pack into a second project that has
its own changes. You will settle a conflict, update the pack to a new version, and remove it again. At the end you
know what a pack carries, what it leaves to the other project, and how to check an install before writing anything.

A content pack is for modders: it moves a piece of a mod into someone else's project. A `.tpatch`
([Package and share a mod](61-share-a-patch.md)) is for players: it turns a clean disc into your finished mod.

## Before you begin

- Both projects are for the same game. A pack made from a Path of Radiance project installs into Path of Radiance
  projects; a Radiant Dawn pack into Radiant Dawn projects.
- Exporting compares your project with the original disc, so the project needs its vanilla files: an overlay
  project (the default) has them; an older extracted project needs its `sys/` folder.
- Save every editor. Installing and removing write the project's files and reload the project.

## How the editor fits together

Most of what you make lives in **shared files**: every item is a record in the game data (`FE8Data.bin` /
`FE10Data.cms`), every name is a line of `Mess/common.m`, every effect a row of the effect registry, every icon a cell
of `window/icon.tpl`. Copying those files from one project to another would throw away the other project's own
changes, so a pack does not carry them. It carries **operations** instead:

| Operation | What it does in the other project |
| --- | --- |
| `item.add`, `character.add`, `class.add` | Appends a record that copies an original one (`copy_of`) with the fields that differ |
| `item.patch`, `character.patch`, `class.patch`, `skill.patch` | Changes fields of an original record; records the values it expects to find |
| `text.add`, `text.patch` | Adds or changes a message |
| `effect.register` | Adds an effect to the registry, with the flags of an original effect |
| `icon.add` | Draws an icon in the first free cell; records naming `@icon:<key>` get that number |
| `battle_weapon.add`, `camera.add` | The item's battle table and its magic cameras |
| `face.add`, `map_anim.add`, `job_line.set`, `support.pair`, `bond.add`, `shop.add_items` | Portrait table row, map model slot, battle model, supports, shop lists |
| `battle_set.copy` | A battle model's weapon set copied as another (`zu/<code>/<code>_no.pak` to `<code>_cr.pak`, with a `cr_` twin of every `no_` role line). A battle loads the set of the equipped weapon's type (a strike: `cr`) and stalls on a black screen without it. The copy is made at install time from the project's own archive, so a re-skinned model stays re-skinned |
| `clip.add`, `battle_role.add`, `map_anim.actions` | A new animation clip in a model's existing archive (`zu/<code>/<code>_no.pak`, `ymu/<folder>/pack.cmp`), role lines in its `zu/<code>.dbx`, map actions marked present in an `FE8Anim.bin` record; the archive's other clips and the user's own lines stay |
| `game_code.item_rules`, `game_code.patch` | The item-rules hook (added by itself when a pack sets item rules), or one Game Code page patch by its id; removing the pack turns it off unless it was on before. When two installed packs list the same patch, removing the one that turned it on keeps it on; the other pack takes it over and turns it off when it goes |
| whole files (`[[file]]`) | Files that belong to one thing only, such as an effect pack `yme/EID_FLUX.cmp`, added or replaced whole |
| recipes | Files rebuilt from a disc the other modder owns (see below) |

Numbers that two packs could both claim (icon cells) are **allocated** at install time: the pack names
`@icon:flux`, and the installer picks a free cell. Everything else is named (`IID_FLUX`, `MIID_FLUX`), so two things
collide only when they have the same name, and the install preview shows it.

The project records each installed pack in `installed_packs.json` and keeps, in `content_packs/<pack id>/`, a copy of
the pack and the files as they were before it. That is what lets you update or remove a pack later.

## Guided walkthrough

### 1. Export the items

1. Open the project that has the items. Choose **File → Export content pack…**.
2. Leave **Only items that differ from the original game** ticked: the list shows your new items (marked *new*)
   and the original items you changed.
3. Select the items. Fill **Pack id** (lower case, for example `dark-tomes`), **Title** and **Version**.
4. Select **Preview**. The preview lists what the pack will hold (`+`), what it only names because every disc has
   it (`=`), and what it cannot carry (`!`, with the reason).
5. Select **Save pack…**.

The exporter follows each item's references: its name and help text, its effects and their effect files, its icon,
its battle table and cameras. For a new item it picks the original item it shares the most fields with as
`copy_of`, so the pack holds only the fields that differ.

### 2. Preview the install

1. Open the second project. Choose **File → Install content pack…** and **Browse…** to the pack.
2. Read the plan. Each operation has a status:
   - **add**: the thing is new here; **change**: an existing thing gets the pack's values;
   - **skip**: the project already has exactly this (installing twice changes nothing);
   - **conflict**: the project has a thing of that name with other content;
   - **error**: the operation cannot apply (for example a `copy_of` record this project removed).
3. Below the list, **Allocated** lines say which icon numbers the pack will use here.
4. **Warning** lines do not block the install, but point at something that will go wrong in game. A class the
   pack adds with no line in `zdbx/jobList.dbx` has no battle model: a unit of that class freezes the game on a
   black screen in its first battle. Add a `job_line.set` operation for it (Path of Radiance).

Nothing is written until you select **Install**.

### 3. Settle a conflict

Double-click a conflict and choose:

- **Keep the project's version**: the operation is skipped;
- **Use the pack's version**: the project's record is overwritten (a record keeps its position in its table);
- **Install the pack's under a new name**: for example `IID_FLUX_2`. Every reference inside the pack to the old
  name follows the new one.

A message key can also conflict without being equal: the game finds messages through a hash of the key, and two
keys with the same hash would show the wrong text. The preview says so; only a new name settles it.

### 4. Install

Select **Install**. Every file is written in one transaction (an interrupted install is rolled back the next time
the project opens) and the project reloads on the page you had open.

### 5. Update or remove

- **Update**: install a newer version of the same pack. The preview says *Updates dark-tomes 1.0 to 2.0*: the old
  version is taken out and the new one put in, in one go, and allocated icons keep their numbers.
- **Remove**: **File → Installed content packs…**, select the pack, **Remove…**. A file nobody changed since the
  install gets its earlier bytes back; a file the pack added goes. In a file that was edited since, each of the
  pack's operations is undone on its own when its target still holds exactly what the pack put there. Anything you
  edited since stays, and the window lists it as **kept** with the reason.

An added record is taken out only when it is still the last of its table: removing one from the middle would
renumber every record after it, which breaks saves and positional references. It is kept and reported instead.

## Recipes: ship only your own work

Some files in a mod are mostly the game's own data: a Radiant Dawn spell effect ported to Path of Radiance, two
effects played as one, a recoloured fireball. A pack can rebuild those at install time from a disc the other modder
owns, instead of carrying the disc's bytes:

| Recipe | Builds |
| --- | --- |
| `effect.port_rd` | A Radiant Dawn `yme/` effect ported to Path of Radiance |
| `effect.merge` | Two effect packs as one (`delay` frames between them) |
| `effect.recolor` | An effect with its texture's colours turned (`shift`) or tinted (`hue`) |
| `icon.from_disc` | An icon cell copied from a disc's icon sheet, allocated like `icon.add` |
| `file.from_disc` | A file copied as it is from a disc (`source`, e.g. `rd:xwp/bowgun/bowgun.cmp`) to `path`: a Radiant Dawn weapon model |

A recipe reads `rd:<path>` or `por:<path>` from a disc in the vanilla store (**File → Vanilla discs**), or a path of
the project itself (so one recipe can use another's output). When the disc is missing, the preview names the file
it needs. The exporter writes `effect.port_rd` by itself when an effect file in your project is exactly the port of
the Radiant Dawn file of the same name.

## Understand every control

| Control | Effect |
| --- | --- |
| Only items that differ from the original game | Hides original items you have not changed |
| Preview (export) | Builds the pack in memory and lists included / referenced / left-out things |
| Save pack… | Writes the `.tcontent` file |
| Browse… (install) | Reads a pack and previews it against this project |
| Double-click a conflict | Skip, overwrite, or rename |
| Install | Writes the plan in one transaction and records it |
| Remove… | Previews the removal (restored / reverted / kept) and asks before writing |

## Interactions and precedence

- A pack can **require** another (`requires` in its manifest). It cannot be installed before that pack, and the
  required pack cannot be removed while it is installed.
- Two packs that draw the same icon picture share one cell.
- A cell is free only when no record uses it, nothing is drawn in it, and no installed pack holds it. On the US Path
  of Radiance disc the first free item icon is 192 and the first free skill icon is 80. A full sheet grows by a row.
- `*.patch` operations record the values they were made against (`expect`). If the project changed one of them, the
  operation is a conflict, not a silent overwrite.

## Save, build, and revert

Install, update and remove write the project's files at once (there is no separate Save) and reload the project.
Build as usual afterwards. To go back, remove the pack: that is the revert. A `.tcontent` file is never changed by
installing it.

## Radiant Dawn

Radiant Dawn packs use the same operation names on `FE10Data.cms`, `FE10Effect.cms` and `Mess/common.m`: items,
characters and classes (added or changed), skills (changed; the game's skill list is fixed), messages, effects,
whole files and `effect.recolor`. Fields use the names of the Radiant Dawn data editor; lists such as a character's
skills are written whole. Battle tables, cameras, portraits, map models, supports, shops and icons are not available
for Radiant Dawn packs yet: the preview refuses them by name.

## Test matrix

| Check | Expected |
| --- | --- |
| Install the pack twice | The second preview is all **skip** and writes nothing |
| Install into a project with a record of the same name | **conflict**; rename installs both |
| Remove right after installing | Every touched file is back to its earlier bytes |
| Edit an original record after installing, then remove | The pack's records go; your edit stays |
| Export from the second project and compare | The new pack's records equal the first pack's |

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| A file you added is listed as original (`=`) | The project has no record of the disc's file list to compare with | Use an overlay project, or keep the extracted project's `sys/` folder |
| *…needs a Radiant Dawn disc* | A recipe reads a disc that is not in the vanilla store | Add the disc in **File → Vanilla discs**, then preview again |
| *names item IID_X, which neither the project nor the pack has* | The pack refers to something it does not carry | Export again with that record selected, or install the pack that has it first |
| *Warning: Class JID_X has no battle model*, or the first battle stays black | The pack adds a class with no `zdbx/jobList.dbx` line; the game opens `zu/.dbx` | Add `{"kind": "job_line.set", "jid": "JID_X", "code": "fig1"}` (any battle model code), or export the class again: export adds its line |
| A record stays after **Remove** | It was edited since, or records were added after it | Read the **kept** line; delete it in the editor if you want it gone |

## Limits and confidence

- Packs move data between projects; whether the result plays is for the game to show: build and play it
  ([Set up Dolphin and build the game](04-dolphin-setup.md)).
- Exporting starts from items in the app; characters, classes and skills follow from them (an item's users are not
  followed). Code mods (`main.dol`) are not part of a pack, with one exception: a Path of Radiance pack whose items
  carry a rule (who may wield them) also installs the item-rules hook in `main.dol`, since the game ignores the
  rules without it. Removing the pack takes the hook out again when no other item has a rule.
- `effect.port_rd` and `effect.merge` need an app version with the Radiant Dawn effect port.

## Related tutorials and references

- [Package and share a mod](61-share-a-patch.md): the player-facing `.tpatch`.
- [Check a project and fix problems](05-check-project.md): run it after installing a pack.
- [Edit visual effects and particles](69-visual-effects.md): effect packs and the registry.
