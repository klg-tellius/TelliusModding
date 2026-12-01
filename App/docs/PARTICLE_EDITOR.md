# Particle effect editor

Open a project, choose **Visual effects**, select an effect, then choose
**Edit particles**. The editor changes the effect's `.ga` member and saves it
back into its `yme/EID_*.cmp` pack. Other pack members are retained.

The tree exposes emitters, stages, curves, keys, animation timing events, and
material alpha, colour, U-scroll, and V-scroll tracks. Select an item, edit its
fields, and choose **Apply fields**. Structural actions add, duplicate, or
remove emitters; add, duplicate, move, or remove stages; add or remove curves;
and add or remove keys. The editor's 3D preview updates after each applied
change and keeps the selected playback frame. Selecting a stage or key seeks to
its frame. **Save effect** writes the pack
through the project's original-preserving save path. The Visual effects page
reloads the changed pack after saving. The page also supports
registry flags and chain links, whole-pack replacement, individual `.g`/`.gs`/
`.ga`/`.tpl` replacement, and texture image replacement.

## Format handling

- Existing fields are patched in place. Unknown control bytes and descriptor
  bits remain untouched unless the user explicitly edits the raw control.
- Structural particle edits append replacement tables and redirect the
  emitter's pointers. Earlier table bytes remain inert in the animation. This
  retains unknown data, though repeated structural edits grow the `.ga` file.
- Changes to events or material tracks rewrite the animation footer and rebase
  the particle table's file-absolute pointers. A no-change apply returns the
  original bytes.
- Integer fields use the game format's ranges. Scale and position controls
  are signed fixed-point values divided by 64; curve key values are signed
  integers divided by `2^shift` at playback.

## Particle size

Every frame the particle update (RFEE01 `0x800158FC`) resets each particle's S and T to the emitter's start
value (mode 1: +0x0E for both; mode 2: +0x12 for both; modes 4 and 5: +0x16 and +0x18; other modes 1.0;
raw / 64), then the stage's curves overwrite them in order: channel 3 sets both, 8 sets S, 9 sets T. The
draw dispatcher (`0x80017B08`) uses them per mode: 1 points (GX point size S x 6, so S pixels wide; T
unused), 2 lines (from the particle back along velocity x S; T unused), 4 billboards (a quad S wide and
T tall), 5 trails (ribbon S wide through the last T positions, 2 to 32); modes 0, 3, 6, 7 are not drawn.
Retail: RD has 29 mode-1, 85 mode-2, 792 mode-4 and 11 mode-6 emitters (754 mode-4 ones with S/T curves),
PoR 42 mode-2 and 532 mode-4; no mode 5 and no channel-3 curve on either disc. Light's emitter was checked
in Dolphin (VX1s/VX1r). The emitter's help line says which case applies (`particle_editor.size_source`).

## Current limits

The preview still approximates the game's particle geometry and GX rendering.
Emitter `+0x0C`, some draw flags, and several source-format fields lack
confirmed game semantics; the UI labels the unresolved control as raw. The
editor does not edit mesh or skeleton geometry in place. Use **Replace part**
for those members. The editor's write operations have been checked against
extracted FE9 effect packs, but the final appearance has not been compared in
Dolphin. Check the finished effect in game before distributing a mod.
