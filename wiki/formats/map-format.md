---
id: "map-format"
title: "Map File Format"
description: "Terrain, placed 3D scenery, tile elevation, and lighting for one chapter"
games: ["path-of-radiance", "radiant-dawn"]
section: "formats"
article_type: "format-reference"
tags: ["Chapter data","Editable"]
aliases: ["tellius_archive.html#/map-format"]
status: "published"
last_reviewed: "2026-10-28"
sources: ["tellius-archive-research"]
cms_collection: "formats"
source_path: "formats/map-format.md"
---
# Map File Format

*Terrain, placed 3D scenery, tile elevation, and lighting for one chapter*

A chapter map defines terrain, placed scenery, tile elevation, lighting, fog, and invisible objective markers. Decompressing `map.cmp` produces a [pack archive](./pack-archive.md) containing `map.bin` and the chapter's 3D scenery models, allowing object records to refer to companion models by filename.

## How the sections build a battlefield

`mapcapacity` establishes dimensions; object descriptions define reusable things; instance records place them; three panel layers describe tile-corner elevation; sparse link grids add per-tile blocking/status bits; and single-record lighting/fog/extra sections set presentation and runtime grid margins. Unit deployment is separate and uses the tactical grid.

## Example: one tree model, many trees

One `mapbuilddesc` can name the tree model and its footprint. Several `mapbuildinst` records can then place that same description at different positions and angles. Editing the description changes every instance; editing one instance moves only that placement.

<div class="table-wrap">
<table><thead><tr><th>Section</th><th>Size</th><th>Contents</th></tr></thead><tbody>
    <tr><td><code>mapcapacity</code></td><td class="num">12B, 1 rec.</td><td>Grid size; <code>scale_unit</code> is an <strong>f32</strong> confirmed always exactly <code>2000.0</code></td></tr>
    <tr><td><code>mapbuilddesc</code></td><td class="num">32B/object</td><td>The model's bounding box as its minimum and maximum corners in (x, y, z) order, three flag-bit bytes, a type byte, model filename</td></tr>
    <tr><td><code>mapbuildinst</code></td><td class="num">12B/inst.</td><td>Placed-instance x/y/angle (unsigned byte; 64 = 270&amp;deg; by the native formula), <code>mapbuilddesc</code> index, the rectangle of tiles the object covers after rotation, and a raw float32 height</td></tr>
    <tr><td><code>uniquepanel</code>/<code>Roof</code>/<code>Base</code></td><td class="num">12B/record</td><td>Four signed corner elevations, three layers (ground+object / ground alone / building); tiles share records through the <code>panelindex</code> grids, which hold 0-based record numbers. The ground layer sits at terrain height <code>&amp;minus;elevation / 400</code>. Each record also points to a terrain-type name (<a class="wl" href="../fe8data/">TerrainData</a>); the combined layer's name is the tile's terrain, the ground layer's the ground under objects <span class="badge confirmed">files + in game</span></td></tr>
    <tr><td><code>maplink</code>/<code>maplinkAt</code>/<code>maplinkAbs</code></td><td class="num">sparse grids</td><td>Count followed by <code>(x, y, value)</code> entries; together they form per-tile status/blocking bitfields</td></tr>
    <tr><td><code>maplight</code>/<code>mapfog</code>/<code>mapgrid</code>/<code>mapextra</code></td><td class="num">1 rec. each</td><td>Ambient+directional light color, fog density/color, grid overlay color, tactical-grid margins and map-mode flags</td></tr>
  </tbody></table>
</div>

## Radiant Dawn

Radiant Dawn's `map.bin` is the same container with the sections renamed, each name prefixed with its map folder (`bmap0101:mapdata`), and wider records. All 128 maps of the US disc share this layout. <span class="confidence confidence--confirmed">files</span>

<div class="table-wrap">
<table><thead><tr><th>Radiant Dawn section</th><th>Path of Radiance equivalent</th><th>Difference</th></tr></thead><tbody>
    <tr><td><code>mapdata</code></td><td><code>mapcapacity</code> + <code>mapextra</code> + <code>mapgrid</code></td><td>Version byte, then width and height as single bytes, the two record counts and the 2000.0 scale; the <code>mapextra</code> record at +0x0C and the <code>mapgrid</code> colour at +0x18; versions 3 and 4 add one and two more words. Half sizes are rounded down.</td></tr>
    <tr><td><code>mapdesc</code></td><td><code>mapbuilddesc</code></td><td>36 bytes per object: the same 32 bytes, then the footprint in tiles along x and z and two zero bytes. There is no map-wide object flag (bit 7 is never set, and bit 6 means "initially hidden"): the base terrain and water plane are the objects whose model has a <code>map_base</code>, <code>map_wall</code> or <code>map_water</code> material. That holds for all 95 ground and 19 water objects on the disc. A map may reuse another map's ground (3-8 draws <code>bmap0307</code>), and ten story maps have none, because their floor is built from props (indoor rooms, the desert, the Tower). <span class="confidence confidence--confirmed">files</span></td></tr>
    <tr><td><code>mapinst</code></td><td><code>mapbuildinst</code></td><td>20 bytes per placement: a lead byte, x, y, angle, a sub-tile offset along x and y, a 16-bit object index, the covered-tile rectangle, the height float and a trailing word</td></tr>
    <tr><td><code>roofindex</code>/<code>roofpanel</code>, <code>baseindex</code>/<code>basepanel</code></td><td><code>panelindexRoof</code>/<code>uniquepanelRoof</code>, <code>panelindexBase</code>/<code>uniquepanelBase</code></td><td>Same 12-byte panel records; <code>panelindex</code>/<code>uniquepanel</code> keep their names</td></tr>
    <tr><td><code>maplink</code>/<code>maplinkAt</code></td><td>same</td><td>32-bit record count; no map uses <code>maplinkAbs</code></td></tr>
    <tr><td><code>maplight</code></td><td><code>maplight</code></td><td>32 bytes: two bytes the loader skips, a light direction as three signed 16-bit numbers (Path of Radiance stores two angles), then four light sets of a model colour and a light colour. Set 1 lights the map's models: with its model colour set to red on the Prologue, the buildings, props and units turned red and the ground did not. Which models use sets 2 to 4 is not traced. <span class="confidence confidence--confirmed">in game</span></td></tr>
    <tr><td><code>mapfog</code></td><td><code>mapfog</code></td><td>12 bytes: one byte the loader skips, then Path of Radiance's record byte for byte (on, curve, start, end, colour); the last four bytes are not read. 100 of the 128 maps have fog on. Red fog starting at 5 and ending at 20 turned the Prologue red in Dolphin. <span class="confidence confidence--confirmed">engine</span></td></tr>
    <tr><td><code>mapshader</code></td><td>none</td><td>Read at <code>0x801369BC</code>: a version byte (0, 1 or 2; 31 maps use 2, 12 use 1, the rest have none), then 13 bytes, four more from version 1 and six more in version 2 (an object index, 0 on every map, with a byte, a value and a colour for that object). Byte 3 is a water switch: it gives <code>map_water</code> an extra pass and a render texture, and turning it off changes how 1-9's marsh is drawn. Byte 8 turns on an extra ground pass in the colour of bytes 10-13 (off on every retail map; red showed as cyan-green patches on 1-9). The other bytes go to the map object at +0x54 to +0x69, read by the map's drawing passes; their meaning is not traced. Map settings edits them. <span class="confidence confidence--confirmed">in game</span></td></tr>
  </tbody></table>
</div>

## Runtime loading

  The native map loader copies the section payload image into RAM using the same offsets as `map.bin` after the first `0x20`-byte header. In live dumps, each chapter's `mapcapacity` bytes appear exactly once, and `mapextra` appears at `capacity_ram + (mapextra_file_offset - 0x20)`. This confirms that the loader preserves section layout while resolving named sections by pointer.

## mapextra

  The first eight bytes are eight independent bytes, not mixed 16-bit fields. Bytes 0 and 1 are the positive counterpart of the base terrain instance's negative placement coordinate in every checked chapter; bytes 2 and 3 are `ceil(x_size/2)` and `ceil(y_size/2)`; byte 5 is the confirmed tactical-grid buffer. The game uses that buffer to compute usable bounds as `min_x=min_y=buffer` and `max_x=x_size-buffer`, `max_y=y_size-buffer`. The trailing word is a set of map flags: its low bits switch on the terrain's texture overlay and the moving-water effect (bit `0x20`, set on every map with water and on none without), and two higher fields are map-mode values read at load. <span class="confidence confidence--confirmed">engine</span>

  The two higher fields are the map's fog of war and its weather, read when the map loads. Bits 18 and 19 give the fog mode: `0x80000` is mode 1, `0xc0000` mode 2 and `0x40000` mode 3. The game keeps the mode only when the difficulty value is 1 (otherwise it is 0); of the chapter maps, only `bmap06` (mode 1) and `bmap15` (mode 2) set one. Modes 1 and 2 are fog of war, with unseen tiles darkened to two different shades; mode 3 builds the fog layer but leaves every tile visible, and the game's fog-of-war checks treat it as no fog. Bits 20 to 24 give the weather kind, 0 to `0x11`, which also picks the battle scenes' sky; a larger value is read as 0. <span class="confidence confidence--confirmed">engine + files</span> Radiant Dawn maps use the same word, with weather kinds past `0x11` and mode 3, which no Path of Radiance map uses. <span class="confidence confidence--strong">files</span>

  Bytes 0–4 also place the terrain's two projected textures. With `x`, `z` a raw terrain-mesh position and `inst` the base terrain's `mapbuildinst` entry, the game maps the mesh into tiles as `x/5 + inst.x`, `z/5 + inst.y`, then:

  - the blend mask: `u = (x/5 + inst.x − (64 − byte0)) / 128 + 0.5`, `v = (z/5 + inst.y − (64 − byte1)) / 128 + 0.5`. Since bytes 0 and 1 equal `−inst.x` and `−inst.y`, this is `u = x/640`, `v = z/640` from the mesh corner on every vanilla map;
  - the light/shadow overlay (the material's last texture): `u = (x/5 + inst.x − byte2) / (2·E) + 0.5`, `v = (z/5 + inst.y − byte3) / (2·E) + 0.5`, with `E = byte4 >> 1` (32 on every vanilla map).

  Mesh X always goes to `u` and mesh Z to `v`: the projection has no rotation, and every vanilla terrain instance has angle 0. Tile `(x, y)` covers mesh X from `5·(x + byte0)` and mesh Z from `5·(y + byte1)`, so tile x runs along mesh +X and tile y along mesh +Z. A top-down picture that has tile `(0, 0)` in its top-left corner must therefore show mesh +X to the right and mesh +Z downwards. <span class="confidence confidence--confirmed">engine + files</span>

## Water

  A map's water is its own model, `<map>_water0` (up to three on one map), placed at the terrain's origin: on the Prologue a flat, half-transparent plane two units below the ground. Its material, `map_water`, has two textures that scroll; the water object's animation file moves no bones and holds only a four-number table, the two textures' scroll speeds (the Prologue's river: −0.124, 0.360, −0.231, −0.572, times the map's clock). <span class="confidence confidence--confirmed">engine + files</span> The game projects the water's textures from above, so the model's texture coordinates are unused and only its outline and height matter. A second texture, when present, fades the surface out near its edge (see [Terrain Texture Blending](../systems/terrain-texture-rendering.md)). <span class="confidence confidence--confirmed">engine</span> The surface covers every tile typed as water, and usually some bank tiles too, under that fade. On the Prologue it lies entirely outside the playable area. The terrain types, not the model, decide where units can go. <span class="confidence confidence--strong">engine + files</span>

## Terrain texture stages

  Chapter terrain can use several material texture stages and a second UV channel. Three-stage base terrain materials are common across the game's maps: the first two texture-stage records share one metadata pattern, while the third has a distinct light/shadow-like pattern and uses the second UV channel. The Prologue's base terrain material, for example, references three textures: a tall macro/detail atlas, a road/cliff blend mask, and a light/shadow overlay. See [Terrain Texture Blending](../systems/terrain-texture-rendering.md) for how a material's textures actually combine at render time.

## Terrain mesh and tile heights

  The land terrain model's vertices are world positions starting at `(0, 0)`, five units per tile; tile 0 of the tactical grid starts at five times the `mapextra` panel offset. Units stand on the elevations stored in the panel layers, not on the mesh itself, so the two only agree because the map's authors kept them in step: on the Prologue and chapter 1, every playable tile corner of the ground layer is at exactly `&minus;elevation / 400` of the mesh height. <span class="confidence confidence--confirmed">files</span> On later maps some tiles stand on props instead — bridges, castle floors and walls: counting placed props too, 98.6% of chapter 6's and 98.8% of chapter 11's tile corners lie on a surface.

  The move and attack grid is drawn from the same corner heights: one flat panel per tile half, each tile split along its top-right to bottom-left diagonal. Vanilla terrain follows those panels exactly in the playable area — every triangle there has its corners on tile corners (on flat ground one triangle may span two tiles, level with both), and split tiles use the same diagonal — so the grid lies on the ground. Placed props sit at their tile's surface through their own height value. A reshaped playable area therefore needs the three to move together: in the Prologue, a hill added to the ground, its tile heights and prop heights raised to match, and the ground cut and flattened onto the tile panels, played correctly, while the same hill with an uncut mesh showed ground through the grid where it bulged inside a tile. <span class="confidence confidence--confirmed">in game</span>

  Tiles share panel records, so new heights need new records and the panel sections grow; everything after them in the file moves, together with every stored pointer and section address that refers to it.

## Link grids

  The three link sections are sparse because most tiles do not need an explicit value: every tile starts open in all four directions (`0x0F`), and the sections only list exceptions. <span class="confidence confidence--confirmed">engine</span> Native loading applies `maplink`, then `maplinkAt`, then `maplinkAbs`; the last one replaces the cell with an absolute low nibble plus that nibble's inverse in bits 4&ndash;7. Low bits 0&ndash;3 are confirmed directional passability openings: west, east, south, north. A later native pass clears those openings if either corner on the shared edge differs from the neighboring tile by 400 height units or more. The higher status bits still need gameplay verification.

!!! info "Placed-object flags, resolved"
    **Map-wide object** (bits 7&ndash;6): the object *is* the map's own base terrain/water-plane model, not merely large — every real object carrying it is literally named after its own map. <span class="confidence confidence--confirmed">confirmed</span>

        **Has a matching animation file** (bit 1 of a third flag byte): set exactly when a matching animation file exists across 873 objects. <span class="confidence confidence--confirmed">confirmed</span>

        **Battle-goal type** (a 3-bit field): a multi-value type recurring across chapters on invisible markers named for conditions such as “ascendancy,” “defense,” and “attainment.” <span class="confidence confidence--confirmed">confirmed</span>

  See [Chapters](../systems/chapters.md) for how this file's chapter-duplication story compares to [dispo's](./dispo-format.md).
