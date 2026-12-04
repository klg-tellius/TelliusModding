---
id: "modding-visual-effects"
title: "Edit visual effects and particles"
description: "Spell and battle effects: the EID_ registry, yme effect packs, replacing packs, parts and textures, cloning a new effect, the particle editor, and the limits of the preview"
games: ["path-of-radiance", "radiant-dawn"]
section: "modding"
article_type: "tutorial"
tags: ["Guide", "Modding app", "Battle", "Effects", "Particles"]
aliases: []
status: "draft"
last_reviewed: "2026-10-20"
sources: ["telliusmodding-source", "tellius-archive-research"]
cms_collection: "modding"
source_path: "modding/69-visual-effects.md"
tutorial_kind: "task"
tutorial_track: "models-and-battle-presentation"
tutorial_stage: "draft"
prerequisites: ["modding-battle-presentation"]
verification: ["source-reviewed", "app-tested", "unknown"]
---
# Edit visual effects and particles

**Route:** Assets → Visual Effects

## What you will make

You will open the Fire tome's spell effect, read how it is built (a registry record, a pack of model, animation and textures, and particle emitters), inspect one emitter in the particle editor, and prepare a copy of the effect under a new name that a weapon could use instead of the original. At the end you can tell which part of an effect to change for a new colour, a new texture or a new timing, and what only Dolphin can confirm.

!!! warning "Untested in game"
    Edited particles, replaced packs and new effects have not been checked in a recorded Dolphin session. The preview draws the raw animation only: the game's own timing and sequencing of effects are not decoded.

## Before you begin

- Know which effect you want: a weapon names its effects in **Battle Weapons** (the Fire tome: **Effect** `EID_K_FIRE`), see [Edit battle presentation](55-battle-presentation.md).
- Keep a copy of any image or `.cmp` file you will import.

## How the editor fits together

An effect has two parts:

- a **registry record** in `FE8Effect.bin`: its `EID_` name, a flags word (only partly decoded: byte 0 looks like a category, byte 2 is always 5) and, for 53 effects, the next effect in a **chain** that plays after it;
- a **pack** in `yme/<EID_NAME>.cmp`: an ordinary model set, with a skeleton (`.g`), an animation (`.ga`) that also holds the particle table and timing events, a mesh (`.gs`) and textures (`.tpl`).

The page lists every registered effect plus any pack without a record (*unregistered*). The **Status** column says which, and *no pack* marks a record with no file. Changes are written at once and the first write of a file keeps its original for **Restore original**.

## Guided walkthrough

### 1. Read an effect

<!-- screenshot 69-a-setup.png -->
<figure class="tutorial-figure" markdown="1">

[![Visual Effects page with EID_K_FIRE selected, its details, buttons, texture thumbnails and the effect preview.](../assets/images/tutorials/screenshots/69-a-setup.png)](../assets/images/tutorials/screenshots/69-a-setup.png)

<figcaption markdown="span">**Assets › Visual Effects** with `EID_K_FIRE`, the Fire tome's spell: its registry flags, the parts of its `yme/` pack, its particle emitters, its textures and the animated preview.</figcaption>
</figure>

Open **Assets → Visual Effects**, type `K_FIRE` in **Search** and select `EID_K_FIRE`. The details read its **Registry flags** (`0x04330500`), the size of each part of its pack (g, ga, gs, tpl), and *Particle emitters: 7 (311 stages)* with the paths of the first emitters. Under the buttons are its textures and the animated preview; the **Skeleton** tab lists its nodes (`f1_pPlane1`, `particle_smoke`…).

### 2. Inspect its particles

<!-- screenshot 69-b-result.png -->
<figure class="tutorial-figure" markdown="1">

[![Particle editor window with the particle tree, the selected emitter's fields and the preview.](../assets/images/tutorials/screenshots/69-b-result.png)](../assets/images/tutorials/screenshots/69-b-result.png)

<figcaption markdown="span">**Edit particles…** on `EID_K_FIRE`: the **Timing events**, the material tracks (alpha, colour, texture scroll) and each emitter with its stages, curves and keys. Select one to edit its fields, **Apply fields**, then **Save effect**; the preview is approximate.</figcaption>
</figure>

Press **Edit particles…**. The tree lists the **Timing events** (7), the material tracks (**Material alpha**, **Material colour (RGB565)**, **Texture U scroll**, **Texture V scroll**) and the seven emitters. Select emitter `0: |particle_smoke|…`: **Emitter properties** shows its path, **Material index** 7, draw flags, scales and initial rotation. Values marked `÷ 64` are stored as fixed point. Open an emitter to reach its stages (frames and curves) and their keys; a selected curve is drawn in the chart.

Change a field, press **Apply fields**, and the preview plays the edit at once. **Save effect** writes the pack; **Undo**, **Discard edits** and **Close** leave without writing. Close it now without saving.

### 3. Prepare a copy

<!-- screenshot 69-c-add.png -->
<figure class="tutorial-figure" markdown="1">

[![Add visual effect dialog with the effect name, the clone and import choices and the flags source.](../assets/images/tutorials/screenshots/69-c-add.png)](../assets/images/tutorials/screenshots/69-c-add.png)

<figcaption markdown="span">**Add effect…**: a new `EID_` name, then **Clone effect** (copy an existing pack) or **Import pack** (a `.cmp` file), and **Copy flags from** an effect whose registry flags fit.</figcaption>
</figure>

Press **Add effect…**. Set **Effect name** `EID_TUTORIAL_FIRE`, keep **Clone effect** on `EID_K_FIRE`, and **Copy flags from** `EID_K_FIRE` (the flags are not fully decoded, so a new record copies them from an effect of the same kind). **Add** writes the new pack and the registry record. To use it, select `FIRE` in **Battle Weapons** and set its **Effect** to `EID_TUTORIAL_FIRE`; edit the copy's particles or texture without touching the retail effect.

## Understand every control

| Control | What it does |
| --- | --- |
| **Search** / **Show** | Filter by name; **Show** All, Registered, Unregistered or Chained effects. |
| Table | **Effect**, **Cat.** (byte 0 of the flags), **Next in chain**, **Status**. |
| **Add effect…** | A new effect: name, then **Clone effect** (copy a registered effect's pack) or **Import pack** (a `.cmp` file, checked first), and **Copy flags from**. |
| **Replace pack…** | Replaces the whole pack with another `.cmp` (also gives a pack to a record that has none). |
| **Replace part…** | Replaces one part of the pack (`.g`, `.ga`, `.gs`, `.tpl`) with a file. |
| **Recolour…** | Recolours the pack's texture: **Tint every colour to this hue** (a glow keeps its white core) or **Turn every hue by this angle** (greys and whites kept), with a before/after preview. A greyscale texture (I4, I8, IA4, IA8) has no colour to change: its colour comes from the material colour tracks of the particle editor. |
| **Replace texture…** | Replaces one image of the pack's texture with a picture (it asks which when there are several), re-encoded in the stored format; a format the app cannot encode is refused. |
| **Register…** | Adds a registry record for an unregistered pack, keeping the pack. |
| **Edit registry…** | Edits the raw flags and the next effect in the chain (a chain that loops back is refused). |
| **Restore original** | Puts back the retail pack of the selected effect. |
| **Edit particles…** | Opens the particle editor (only when the animation has a particle table). |
| Textures | The pack's textures as thumbnails. |
| Preview | The pack played with its animation; particle stages render as preview geometry. |

### Particle editor

| Element | What it edits |
| --- | --- |
| **Timing events** | Frame and codes of each event; codes can move the effect, mark hits, play sounds and other game actions. Keep codes you do not know. |
| **Material alpha**, **Material colour (RGB565)**, **Texture U scroll**, **Texture V scroll** | One track per `.gs` material: keys as `frame:value` pairs, mode 0 interpolates, mode 1 holds. |
| Emitter | **Emitter path**, **Material index**, **Draw flags**, the unknown control at +0C (raw), mode scales, line width, mode 2 alpha, initial S/T scale and rotation. **Add stage**, **Duplicate emitter**, **Remove emitter**; **Add emitter…** at the top. |
| Stage | Start and end frame and its curves. |
| Curve / key | The channel, the value divisor shift, and frame/value keys, drawn in the chart. |
| **Apply fields** | Applies the shown fields to the effect in the editor. |
| **Save effect** / **Undo** / **Discard edits** / **Close** | Write the pack, undo the last change, drop all edits, close (asks when edits are unsaved). |

What sets a particle's size depends on the emitter; the help line under an emitter's fields names it:

- **Draw flags** mode 1 (low three bits = 1), points: the **Mode 1 scale** is the dot's width in screen pixels.
- Mode 2, line particles: the **Mode 2 scale** sets each streak's length, which runs back from the particle along its movement. The initial S/T scale is not used.
- Mode 4, billboards: the **initial S/T scale** is the width (S) and height (T) of the square the texture is drawn on.
- Mode 5, trails: S is the trail's width and T the number of past positions it runs through (2 to 32). No retail effect uses it.
- Modes 0, 3, 6 and 7 are not drawn as particles.

These values are only where each particle starts, every frame. Curves on the stage then replace them: **scale S** (channel 8) replaces S, **scale T** (channel 9) replaces T, and the **common scale** (channel 3) replaces both. Almost every billboard in the retail effects has scale S and T curves, so the initial value rarely shows. To resize such particles, edit the curves' keys, or lower each curve's **scale shift** by 1 to double them (by 2 to make them four times bigger). <span class="confidence confidence--strong">engine</span>

Checked in game on Radiant Dawn's Light spell (`EID_K_LIGHT`): its billboard emitter has scale S and T curves. Four times the initial S/T changed nothing on screen; four times the curves drew the particles over 3.3 times the area. <span class="confidence confidence--confirmed">in game</span>

## Things to try next

1. **A new colour.** In the copy, change a key of **Material colour (RGB565)** and watch the preview.
2. **A new texture.** Draw an image of the same size as the copy's texture (its thumbnail shows the look), then **Replace texture…** on the copy.
3. **A chain.** Read `EID_BREATHRED` with **Show** Chained: its **Next in chain** plays after it.
4. **A slower spell.** Move a stage's end frame later and check where the hit lands in **Render fight**.

## Interactions and precedence

- A weapon, a skill or a script names an effect by its `EID_` name; the registry finds the pack by the same name. Renaming breaks every user.
- A tome's spell timing comes from its effect's events, not from the caster ([Battle Staging & Camera](../systems/battle-staging.md)).
- Editing a retail effect changes every user of it. Clone first when only one weapon should change.
- An emitter's material index must exist in the pack's mesh; the editor refuses a save that points past the last material.

## Test matrix

| Case | Setup | Expected result |
| --- | --- | --- |
| Baseline | `EID_K_FIRE` selected | 7 emitters, 311 stages, the fire preview |
| Intended change | Clone as `EID_TUTORIAL_FIRE`, Fire's **Effect** set to it | Fire plays the copy; the retail effect is unchanged |
| Boundary | **Add effect…** with a name that is not `EID_…` | Refused: names look like `EID_SOMETHING` |
| Likely failure | An emitter material index past the mesh's materials | **Save effect** refused with the material count |

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| **Edit particles…** is disabled | The effect's animation has no particle table, or it has no pack | Pick another effect, or **Replace pack…** |
| The preview shows nothing | The effect is made of particles only, or its nodes use flags the viewer does not pose | Read the details and the particle editor; check in the app's **Render fight** or Dolphin |
| *This effect changed since the particle editor opened* | The pack was replaced while the editor was open | Reopen the editor |
| The weapon plays no effect in game | The name in **Battle Weapons** is not registered | Check **Status**; **Register…** an unregistered pack |

## Save, build, and revert

Every action is written to the extracted files at once (the particle editor only on **Save effect**) and logged in **Changes this session**. **Restore original** reverts the selected effect's pack. A new effect is removed by restoring `FE8Effect.bin` and deleting its pack. Build the disc to test.

## Effects on a new weapon

To give a new weapon its own coloured effect: **Add effect…** with **Clone effect** on an effect the game's weapons of that type already play (on a sword, `EID_REPPU1`, Ragnell's wave), **Recolour…** the copy, then pick it in **Battle Weapons** (or **New weapon…**). The Battle Weapons page lists, under the selected weapon, the effects vanilla weapons of its type play, and asks before applying any other: an effect made for another type of weapon can crash the battle. A clone counts as its source, since it keeps the same skeleton and animation.

## Limits and confidence

- The registry and pack formats, the page and the particle editor are source-reviewed; the inspection and the clone dialog in this lesson were done in the app (app-tested).
- The registry flags are only partly decoded, and the meaning of the emitter control at +0C is not confirmed.
- The preview approximates particles and does not play the game's effect sequencing. Every visual result needs Dolphin.

## On Radiant Dawn

The Visual effects page lists Radiant Dawn's effects from `FE10Effect.cms` and works the same way, with more to edit in the registry. **Edit registry…** on a registered effect sets its description, its raw flags, four parameter bytes, up to two child effects that play with it, its sound group and its numeric aliases.

**Edit particles, tracks and events...** opens the same particle editor on a Radiant Dawn `.ga`. Radiant Dawn keeps the particle table in footer slot 13 (the same table as Path of Radiance's slot 8), so emitters, stages, curves and keys edit the same way. Its tree also lists the material tracks: alpha (slot 6), colour (7, 14, 15), texture translation (8, 9), rotation (10) and scale (11, 12). **Timing events** takes one key per frame with `code:parameter` pairs (`1000:0, 31:-1`); codes from 1000 up play the sound **Sound Tables › Animation sounds** names. A changed block is written at the end of the file and its footer entry repointed, so the rest of the file keeps its offsets. The button is enabled for every pack with a `.ga`, with or without particles.

The model viewer's event dialog and the Blender round trip carry the same events: the glTF export writes them to the animation's `fe10_events` extra, and the import writes them back and keeps the rest of the footer (tracks, particles) of the animation it replaces.

### Use a Radiant Dawn effect in Path of Radiance

A Radiant Dawn pack's `.tpl` loads in Path of Radiance as it is; its `.ga`, `.g` and `.gs` need converting, which `formats/effect_port.py` does (`port_fe10_effect_pack`, no page yet):

| Radiant Dawn | Path of Radiance | Conversion |
| --- | --- | --- |
| Footer slot 5, events | Slot 0 | Codes 0 (blow lands) and 1 (miss) kept; code `0x11` (jump to the target) added at frame 0, since Radiant Dawn places a spell on its target itself; code 5 written as 55 on battle-scene (`EID_K_`) effects and dropped on map effects; other codes and every parameter dropped |
| Sound codes (1000 and up) | Same numbering | Codes missing from Path of Radiance's `gcfesnd.bin` (all dark magic cues, 1203–1209 and 2220–2225) replaced by thunder or Resire cues |
| Slot 6 alpha, slot 7 colour | Slots 1 and 2 | Copied |
| Slot 13 particles | Slot 8 | Copied, file-absolute pointers moved |
| Slot 0 bone visibility | — | Baked into scale curves of the bone (zero while hidden) |
| Slots 8–12, 14, 15 (texture translate, rotate, scale, extra colour) | — | Dropped: no Path of Radiance effect reads them |
| `.g` bone numbering at `+0xEC` (index × 16) | Plain index | Renumbered |
| `.gs` material word at `+4` (u16): draw mode. Blend in `0xE000`: `0x2000` additive, `0x4000` subtractive, `0x6000`/`0x8000`/`0xA000` colour-multiply modes, none = alpha-blended; depth in `0x30`: `0x20` no depth test or write. Shapes and particle emitters both draw with their material's mode | Material flags: `0x4000` takes the callback path, which binds no texture when no callback is attached; `0x1` changes the TEV order. Draw mode comes from shape flags (`0x40` additive, `0x80` subtractive, `0x100` no depth) and from the particle emitter's draw flags at `+6` (`0x1000` additive, `0x2000` subtractive, `0x4000` no depth) | Material word cleared; its mode set as shape flags on every shape and as draw flags on every particle emitter that uses the material. The multiply modes have no Path of Radiance flag (none of the dark magic packs uses them) |

Without the `.gs` step, materials with `0x4000` (the dark "hole" and "face" parts of Worm and Carreau) draw as flat squares. Without the particle step, additive sparks, whose images (CMPR) have a black background and no transparency, draw as dark squares (both seen in Dolphin on Carreau).

To give two items the same spell in different colours, `recolor_effect_pack` copies a Path of Radiance pack under a new name with every coloured texel, material colour and colour-track key set to one hue; greys stay grey, and grey (`I4`/`I8`/`IA4`/`IA8`) textures take the new colour from their material.

To mix two spells into one, `formats/effect_merge.py` (`merge_effect_packs`) adds a second pack's bones, meshes, materials, textures, bone animation and material tracks to a first pack, after renumbering them, and can delay the second one so both blows land on the same frame. The first pack keeps its events, particles and length. The particle table holds file offsets, so any rewrite of a `.ga` that moves it must move them as well (`animation.relocate_particle_table`): left pointing at the old place, the battle hangs on a grey screen as the spell starts (seen in Dolphin).

The new effect then needs a registry record (flags copied from a Path of Radiance effect of the same kind), an item **Effect** for the map and a **Battle Weapons** `effectId` for the battle scene. A new tome also needs its two magic cameras, `<NAME>_at0` and `<NAME>_at1` in `xcam/magic/cam.cmp`.

<span class="confidence confidence--plausible">plausible</span> The draw-mode bits come from both games' code (Radiant Dawn `0x800186C8`; Path of Radiance `draw_gs_shape_list` `0x8006C2A4` and the particle drawer at `0x8014E954`, US discs). Material bits `0x1000`, `0x0400` and `0x0008`, which Radiant Dawn sets on most effect materials, are not decoded. The code 55 and `0x11` choices, the replaced sounds and Radiant Dawn's mode-1 (point) particles, which no Path of Radiance effect uses, are untested in game; the dropped texture tracks make scrolling textures stand still.

## Related tutorials and references

- Before: [Edit battle presentation](55-battle-presentation.md)
- Next: [Edit battle cameras](70-battle-cameras.md), [Simulate and render a fight](56-battle-simulator.md)
- Reference: [FE8Effect.bin](../formats/fe8effect.md), [Battle Staging & Camera](../systems/battle-staging.md)

---

[← Previous: Troubleshoot crashes, missing data, and bad builds](64-troubleshooting.md) · [All tutorials](index.md) · [Next: Edit battle cameras →](70-battle-cameras.md)
