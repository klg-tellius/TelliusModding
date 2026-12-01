# Radiant Dawn undecoded inventory

This is the canonical queue for RFEE01 decoding work. It tracks unknown data and behavior that can
affect editing or simulation; historical phase plans are not status documents. An item leaves this
file only after its meaning is documented, the implementation is updated, and the relevant tests
pass. Last reconciled: 2026-10-31.

## Status on 2026-11-18 (release 1.0), updated 2026-12-01

The priority tables below are the queue as it stood on 2026-10-31; the dated sections after them record
what was done since. Where they disagree, the dated sections are right. Closed since the tables were
written:

| Item | Now |
|---|---|
| TEXT-01 | Closed: the European single-byte table is `fe10_message.EU_TABLE` (2026-11-15) |
| MAP-01 | `mapshader`: every version-1 field reaches the map object where the renderer reads it (+0x54..+0x69, the two hundredths as floats), checked in RAM in game (MS3, 2026-12-01). What each control looks like is still from the code: the per-field screenshots (MS_*) can't show it on 1-1, whose river is beyond the camera's reach, and the tint pass is off on every retail map. The version-2 per-object colour is unchecked |
| SAVE-02 | Closed: a flag set (S8) and a flag cleared (S9) both survive the game's own save (2026-11-18) |
| SAVE-03 | Closed: an edited forged weapon (name, the four steps, colour) loads and survives the game's own save (in-game check S11, 2026-12-01) |
| SAVE-05 | Convoy (S2) and Start a chapter from its opening, which uses `move_to_chapter` (S3), checked in game; the chapter, phase and turn fields alone are not: they only matter in a mid-map (checkpoint) save, and none is on this machine |
| SAVE-08, SAVE-09 | Closed: the European and Japanese saves are read and were loaded in game (2026-11-16) |
| GFX-01 | Classified: particle emitter +0x0C has no reader in RFEE01 (no-reader) |
| GFX-02 | Classified: `.gs` texture +2/+3 named, texture +6 and flag bits 0x2/0x4/0x8 have no reader |
| GFX-03 | Classified: bone flag 0x2 selects the quaternion and the skin matrix; nothing tests 0x4 |
| DATA-01, DATA-03 | Closed: PersonData tail +18 and ItemData block 2 are copied by the loaders and never read (2026-12-01) |
| TEXT-02 | `01 '='` closed as inert (2026-12-01); talk-window art composition still open |
| GFX-05 | Closed: portrait +0x20..+0x2E and the Sound Room word named from their readers (2026-12-01) |
| SAVE-04 | Closed: FGPT forge experience, RELD Path of Radiance support carry-over, `T  T` rolling-rock path pool (2026-12-01) |

Byte coverage of the three discs (HOME Menu and `client.bin` out of scope; the two `.brsar` sound archives are now measured too, with no open byte): RFEE01 12.4 KB, RFEP01
15.2 KB, RFEJ01 11.8 KB left (0.0006 % each), listed at the end of this file. Path of Radiance, same
measurement on 2026-11-18: GFEE01 2.3 KB (0.0004 %), GFEP01 2.4 KB once `MovieCaptionData.bin` is
decoded (`por_captions`), GFEJ01 2.3 KB once the Japanese `tut_data.bin` (20-byte rows) is read.
The items still open are the runtime-unknown and verification-gap rows (P0, P1, P3), which need
Dolphin checks rather than decoding.

## Status vocabulary

- **undecoded-bytes**: bytes are preserved, but their structure or boundaries are not fully known.
- **semantic-unknown**: structure and type are known, but the field's meaning is not established.
- **runtime-unknown**: on-disc data is understood, but executable behavior/order/state ownership is incomplete.
- **verification-gap**: an implementation exists but lacks a recorded corpus or Dolphin check.
- **inferred**: corpus correlation exists without a confirmed runtime reader.

Priority is based on corruption/editing risk first, then user-visible coverage.

## P0 — save integrity and framing

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| SAVE-02 | verification-gap | `save_file_fe10.py`, Saves UI | The virtual payloads are confirmed as 16, 16, and 48 bytes; BMST flags are now structurally located at `+0x102` and editable by slot. Flag on: checked in game 2026-11-18 (in-game check S8, flag 127 set in a file, still set in the save the game writes after 1-1) | Parse the complete tail; a flag-off check | Located following state plus a flag-off load and re-save check |
| SAVE-03 | verification-gap | `save_file_fe10.py`, Saves UI | The eight saved bytes are now typed as signed Might/Hit/Critical/Weight-reduction steps plus RGBA; existing forged convoy entries are editable, including variable-length names | Load an edited copy in Dolphin and re-save it | Edited forged item retains name, stats and colour after load/re-save |
| SAVE-04 | semantic-unknown | `SAVE_NOTES.md` | `KZND` and `RELD` counted records plus the fixed `T  T`/`DEBU` framing now have tested codecs; FGPT's three words, the `T  T` fields, and RELD's value byte remain unnamed | Trace direct consumers of the structurally isolated fields | Semantic names or explicit reserved/unused findings plus mutation tests |
| SAVE-05 | verification-gap | `save_file_fe10.py`, Saves UI | chapter/phase/turn, convoy edits, and `move_to_chapter` write successfully. Convoy: checked in game 2026-11-18 (in-game check S2, an Iron Sword added to a free slot is in the convoy the game re-saves). chapter/phase/turn and `move_to_chapter` still have no recorded game check | Exercise copied saves in Dolphin across early, split-army, and Endgame records | Recorded load, inventory, resume, and re-save checks with valid CRCs |

### 2026-10-30 save milestone

- Corrected the physical layout from rotating copies to six independent files plus six checkpoints.
- Confirmed variable forged-item framing: NUL-terminated name (24-byte limit) plus eight opaque bytes.
- Traced the shared unit vtable: each of the four virtual members writes 12 data bytes.
- Traced BMST vtables: the first two write 16 data bytes each and the final member writes 48.
- Added a guarded 128-bit BMST flag codec and a slot editor under Tools › Saves.
- Added a counted KZND runtime-bond codec with fixed-size in-place editing.
- Added codecs for `T  T`'s fixed 0x608-byte layout and RELD's counted five-byte records; the
  remaining work on those sections is semantic rather than boundary decoding.
- Closed SAVE-01: ITBL's eight counted tables and all 254 UNIP slots now parse structurally,
  including variable skills/items, forged names and the RelianceData-dependent support tail. Every
  active record in the real-save corpus rebuilds byte-for-byte and lands exactly on `SOKO` without
  scanning unit contents for tags.
- Decoded SAVE-03's payload from the typed `ForgeRecord` getters/setters: four signed step counts
  (Might, Hit, Critical, Weight reduction) and RGBA. Existing forged convoy entries can now be edited
  safely in the Saves UI; only the Dolphin persistence check remains.
- Synthetic tests and the available `G:\ROM` real-save corpus pass byte-identical round trips; a
  mutated-save Dolphin check is still required before SAVE-02/SAVE-05 close.

### 2026-11-15 units, supports and system record

- A unit's class (`UNIP +0x02`), army (`+0x04`), items, skills and supports are edited from the Saves
  page's Units tab, the same tabs and controls as Path of Radiance (the separate RD save screen is gone).
- Item state word: uses in the high byte, flags in the low byte (0x80 on the equipped weapon only, 0x20
  forged). Checked on 83 units of an Endgame file: every uses byte within the item's maximum. The 0x10
  flag (on some army-0 units' first item) is unnamed.
- Skill entries: the first byte is the source (0 the character's skills, 1 the class's, 2 taught by a
  scroll), from the same file. The second byte (3, 2, 1, 0) is unnamed.
- Support state: active partner = the partner's number in the save's own character list; on every
  saved pair both units point at each other and the partner's RelianceData slot is the one past a
  threshold (Micaiah-Sothe 151, Ike-Soren 100 and 83). The rank follows `get_unit_support_rank`
  (points past 50/100/150).
- System record (`FE10ASYS`): `0x80245888` writes a 64-bit set (+0x1C), a 128-bit set (+0x24),
  0x60 bytes (+0x34), two 128-bit and three 64-bit sets (+0x94..+0xCC), eight u16 values (+0xCC),
  30 records of 24 bytes (+0xDC), two bytes, two bytes and a u32 (+0x3AC..+0x3B4). The sizes match
  the RAM layout at `0x80427820` and end exactly where every save's data ends (0x3B4). Named
  2026-11-16 (SAVE-06, see the Phases 3-4 section); the Saves page edits them by name.
- Flag slots are named from the scripts: campaign flags from `startup.cmb`, chapter flags from the
  script of the file's map (`bmap0407a` → `C0407a.cmb`, else `C0407.cmb`).
- `T  T` is the map's tile-record table, laid out as Path of Radiance's: 128 records of x, y, type,
  subtype and four values, then the live count. A file saved on 4-7e holds eight live range-overlay
  records (type 6, Path of Radiance's number) inside the map's grid; records past the count keep stale
  bytes: earlier maps' records (chest opened, 0x23) or RAM addresses in files saved between chapters.
  The Saves page's Map objects tab edits them on both games. The 0x200-byte block and the word after
  the count stay unnamed.

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| SAVE-06 | mostly closed 2026-11-16 | `save_file_fe10.py` system parts | Named from their readers; left: unlock bit 4, +0x3AE and +0x3B0 (no reader found), the clear record's character (from 0x80287358) and the unit of its time total | In-game: clear a file and compare | Real-save test: each clear record's difficulty bit is set; bit edits round-trip |
| SAVE-07 | closed | Saves › Units | Checked in game 2026-11-18 (in-game check S1): Micaiah edited to Light Sage with an Elixir, Paragon and Edward support at the C threshold. Her runtime unit has each change on 1-1, and the save the game writes at the chapter end keeps all four | — | Done |

## P1 — map edit safety

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| MAP-01 | verification-gap | `map_file.py`, `MAP_NOTES.md` | `maplight`, `mapfog` and versioned `mapshader` now have typed readers, patch-in-place writers and Map Settings controls. Loader tracing establishes every boundary and runtime destination; a few shader controls retain offset-based names where their exact visual role is narrower than the evidence | Run controlled lighting, fog, base-pass and water-pass mutations in Dolphin | Recorded scenes match the typed controls; remaining offset-based shader names are either refined or explicitly retained as low-level controls |
| MAP-02 | verification-gap | `map_file.py`, `MAP_NOTES.md` | Runtime tracing resolved +0x1C..1F as map-wrap enable/X/Y step/duration, +0x20 as an affinity-name pointer (`invalid` on every v4 retail map), and +0x24 as a terrain-height ceiling. Versions 2/3/4 now parse as exact 32/36/40-byte records; scalar controls are editable and the pointer is read-only | Run controlled wrap and ceiling mutations in Dolphin | Controlled scenes confirm the traced semantics; semantic/runtime tracing is complete |
| MAP-03 | verification-gap | `map_file.py`, `MAP_NOTES.md` | The typed runtime reader proves +0x00 bit 0 is X mirroring, +0x04/+0x05 are signed 1/64-tile offsets, and +0x10 is loader-skipped reserved data; parser accessors, patch fields and transform math are implemented | Exercise mirror/sub-offset edits in Dolphin | Controlled mutation scenes match the app transform; semantic/runtime tracing is complete |
| MAP-04 | verification-gap | `map_file.py`, `map_props.py`, `MAP_NOTES.md` | Every flag is classified: 20 retail-active bits have exact constructor/update consumers, three non-retail bits have dormant executable paths, and nine bits are ignored/legacy; hidden bits remain preserved | Run targeted mutation scenes for animation, render-priority, bounds, house, marker, roof and door controls | Recorded Dolphin scenes match the 20 traced controls |

### 2026-10-30 map milestone

- Reconciled the implementation with the research: the checked-in parser previously recognized only
  Path of Radiance names and sizes despite the status note claiming RFEE01 support.
- Added automatic prefixed-section handling, versioned `mapdata`, 36-byte `mapdesc`, 20-byte
  `mapinst`, RFEE01 roof/base aliases and u32 sparse-link counts.
- Parsed all 128 extracted RFEE01 maps with declared counts and terrain dimensions.
- Made existing placement edits patch-in-place so RD-only lead/sub-tile/trailing bytes survive.
- Added native-size object/instance growth tests and retained the full FE9 format suite.
- Structurally closed MAP-01's byte boundaries: every retail light and fog record is 32/12 bytes,
  and every shader is exactly a 16-byte header plus four bytes per byte-zero entry count. Typed
  readers/writers reproduce all three sections byte-for-byte across all 128 maps; remaining work is
  assigning renderer semantics and checking mutations in Dolphin.
- Traced the RFEE01 mapdata and placement constructors. Added semantic affinity/terrain-ceiling
  fields, decoded fractional placement and mirror behavior, classified the trailing placement word
  as reader-skipped reserved data, and applied verified map structures/function names to Ghidra.
- Traced RFEE01 mapdesc flag packing and its terrain/animation accessors. The editor now offers
  20 directly traced, retail-active RD bits and preserves every unexposed bit, instead of presenting PoR's
  visibility/objective labels. Corpus analysis also disproved PoR's A6+A7 terrain identity for RD;
  Ghidra now carries the 36-byte descriptor type and named flag consumers. Dolphin was intentionally
  skipped, so MAP-04 remains a verification gap rather than closed.
- Resolved B7 independently: it selects a random starting entry from animation track `0x37` before
  the normal C2 update. All 79 retail carriers also have C1+C2 and are ambient animated actors or
  effects. C6 only removes the final entry from that random set; its other 3,199 placements never
  enter a C6 test and are inert legacy tags.
- Resolved B6 from the same runtime loop: it delays the next animation reseed by an animation-length
  countdown and, when paired with B7, randomizes two orientation inputs before rebuilding the model
  transform. Its sole retail carrier is `bmap0309/boco01`, with 16 zero-angle placements.
- Completed the full constructor/update matrix. A0/A3-A6, B0-B2, C5/C6 and effect E5/E7 now have
  exact runtime roles. A1/A2/E6 have dormant executable consumers but no retail carriers; A7,
  B3-B5, C0, C7, E0, E2 and E3 have no effective RFEE01 reader and remain preserved.

### 2026-11-04 map-environment milestone

- Implemented RFEE01's fixed 32-byte `maplight`: its signed direction vector and all four selectable
  model/light RGB pairs are editable, while the skipped prefix remains untouched.
- Implemented the 12-byte `mapfog` with unsigned start/end distances at the RFEE01 offsets; its
  skipped prefix and four-byte tail remain preserved.
- Implemented `mapshader` versions 0/1/2 as 16/20/24-byte records, including the scaled controls,
  primary/secondary colours and dormant version-2 object override. Map Settings exposes the traced
  material controls without pretending offset-only renderer roles are more specific than proven.
- All 128 extracted RFEE01 maps satisfy exact section-size/version checks and same-value identity
  writes for light, fog and shader. Targeted edits change only their intended bytes.
- Added `RdMapParameters` for mapdata versions 2-4. Map Settings now exposes wrap enable/steps/
  duration and the v4 terrain-height ceiling, displays the resolved affinity name without rewriting
  its pointer, and preserves all version-specific bytes. The 128-map corpus validates exact
  32/36/40-byte sizes and identity patches.
- Completed the RFEE01 placement path: Map Objects exposes X mirroring and signed 1/64-tile X/Y
  offsets, known-bit writes preserve the rest of the lead byte, and previews, terrain-height work
  and GLB export use the descriptor-footprint mirror/fractional transform.

## P2 — FE10Data semantics

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| DATA-01 | semantic-unknown | `fe10data.py`, `FE10DATA_NOTES.md` | Loader tracing named the extra skill, biorhythm selector/increment and withdrawal mask, and proved `+0x01/+27` reserved; only tail `+18` / runtime `PersonData +0x20` remains unknown | Trace consumers of runtime `PersonData +0x20` | Name the last byte or prove it reserved/unused |
| DATA-03 | semantic-unknown | same | `ItemData +12` is the signed English-article selector, `+13..+15` are skipped zero padding, and `+16` is the nine-colour palette index; optional-flags bit 1 adds an eight-byte block absent from all retail records whose runtime fields `+0x2D..+0x34` remain unnamed | Trace producers or readers of the second optional block | Name the eight bytes or prove the block is unused exporter residue |

### 2026-10-30 JobData milestone

- Closed DATA-02 from executable readers: `+0` is base weight; `+1/+2` and `+3/+4` are
  kind/signed-value weight modifiers; `+7` is the promotion threshold; `+8` is the TerrainData
  movement-cost column; `+0x0B` is base vision; and `+0x0C..+0x0F` is a skipped zero word.
- Corrected the tactical-data adapter, which had hard-coded RD movement type to zero and read the
  old mislabeled `weight` byte instead of base weight.
- Applied `/FE10_RE/JobDataRuntime` and loader/reader comments in Ghidra; the read-only verifier
  reports zero failures.

### 2026-10-30 ItemData milestone

- Named the article selector and display-colour index from `get_item_article` and `get_item_colour`;
  classified the intervening three zero bytes as loader-skipped padding.
- Corrected the final byte from a block count to flags: bit 0 adds ten stat bytes and bit 1 adds a
  separate eight-byte block, followed by record alignment. The codec now preserves the second block
  when adding or removing stat bonuses instead of multiplying a supposed count by twelve.

### 2026-10-30 SkillData milestone

- Closed DATA-04: `get_skill_article` identifies `+0x1D` as the signed English article selector,
  with the same -1/0/1/2/3 convention as items. `+0x22/+0x23` are zero alignment bytes between the
  two one-byte list counts and the aligned list pointers; all 142 retail records are zero.

### 2026-10-30 ChapterData milestone

- Closed DATA-05. `get_chapter_enemy_level_bonus` selects `+0x85/+0x86/+0x87/+0x88` for the save
  difficulty byte Easy/Normal/Hard/Maniac respectively, so the last unknown setting is the Maniac
  enemy-level bonus. The editor now exposes all four values rather than only `+0x88` as unknown.

## P3 — gameplay parity

The detailed breadth dashboard remains `GAMEPLAY_SYSTEMS_INVENTORY.md`; the rows below are the
execution order, not a duplicate function catalogue.

| ID | Status | Scope | Required closure |
|---|---|---|---|
| GAME-01 | runtime-unknown | combat-unit construction, authority, triangle/rank/ledge order and clamping | Typed call chain plus isolated combat comparisons |
| GAME-02 | runtime-unknown | strike queue: Vantage, brave, Adept, mastery, doubling | Typed queue writers/consumer and controlled ordering cases |
| GAME-03 | runtime-unknown | RNG initialization, save/load ownership, forced-outcome consumption | Reproduce sequences across boot, save, load, and combat branches |
| GAME-04 | runtime-unknown | random/BEXP growth assembly, caps, Blossom, fallback and tie-breaking | Equal-growth and cap-boundary test matrix |
| GAME-05 | runtime-unknown | Laguz transition gates and save ownership | Battle/turn/rescue/status/death/save transition matrix |
| GAME-06 | runtime-unknown | status, fog/sight/torch, objectives, action lifecycle | Native traces plus map-level Dolphin scenarios |
| GAME-07 | runtime-unknown | forge, gold/warehouses, army split/rejoin, BEXP, battle records | Trace ownership and transfer at every part boundary |
| GAME-08 | runtime-unknown | recruitment, defeat, endings, clear data and New Game initialization | Story-state/save comparisons across representative endings |

## P4 — regional text and scripts

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| TEXT-01 | undecoded-bytes | `fe10_message.py`, `TEXT_NOTES.md` | EU `d_`, `f_`, `s_`, and `i_` messages use custom single-byte text tables | Recover runtime tables and select codec by language prefix | Every byte round-trips and accented text renders correctly in Dolphin |
| TEXT-02 | semantic-unknown | `TEXT_NOTES.md` | command `01 '='`, one glyph-path command, talk-window art composition | Trace command dispatch and window resource construction | Named commands/layers or explicit inert classification |
| SCRIPT-01 | verification-gap | `SCRIPT_NOTES.md` | PAL/JP native tables and region-specific scripts are not checked | Diff native tables and rerun compiler/corpus suites per region | Region-specific byte-identical script round trips and native catalogues |

## P5 — graphics and registry residue

| ID | Status | Owner | Open evidence | Closure route | Exit test |
|---|---|---|---|---|---|
| GFX-01 | undecoded-bytes | `3D_PIPELINE_STATUS.md`, particle codec | 581 emitter `+0x0C` controls, 1,162 bytes total | Runtime watchpoint or confirmed producer evidence | Named field or demonstrated unused/exporter-residue classification |
| GFX-02 | inferred | `gs_file.py`, model pipeline | texture descriptor `+6` and texture flags `0x2/0x4` correlate imperfectly with wrap modes | Trace authoring input or every material consumer | Semantic classification without relying on corpus correlation alone |
| GFX-03 | semantic-unknown | `skeleton.py` | skeleton flags `0x2/0x4` and seed-matrix behavior | Trace bone matrix builder and nonzero samples | Named flags/matrices with animation regression tests |
| GFX-04 | semantic-unknown | `fe10_anim.py`, `fe10_battle.py` | many records are structurally relocatable but retain opaque metadata | Trace table-specific runtime consumers, starting with editable/high-variance fields | Per-field schemas instead of broad raw-record editing |
| GFX-05 | semantic-unknown | `fe10_faces.py`, `soundroom.py` | portrait halfwords and FE10 Sound Room's extra word are preserved | Trace their direct consumers | Named fields or proven reserved values |

## Completion rules

Closing an item requires all applicable evidence:

1. Runtime reader/writer or producer evidence, not a name inferred only from value correlation.
2. Ghidra names, types, and comments applied with a read-only verifier.
3. Format/research documentation updated.
4. Synthetic boundary tests and byte-identical corpus round trips.
5. A copied-save/disc Dolphin check when behavior or persistence changes.
6. Removal of the corresponding `unknown_*` label, or a documented reserved/unused classification.

## 2026-11-15: European and Japanese discs (parity Phase 3)

- **Game Code on RFEP01 and RFEJ01.** Every RD entry's US sites move to the other builds through `rd_region_table.py` (made by `tools/build_rd_region_table.py` with `game_code/region_map.py`). Each moved entry was checked against the retail executable (its original bytes there, after branches and data addresses move) and applied and reverted with `game_code.verify`: all 137 entries plus story order, hub routing and the chapter jump on RFEP01; on RFEJ01 all but `rd.skill.wrath_hp_ratio`, whose rule differs (JP 0x80027F74 loads 0.2 and compares strictly). Seven JP sites were placed by hand (`MANUAL` in the tool). **Not checked in Dolphin.**
- **SAVE-08: the Japanese save layout.** `FE10_JP.dat` is 0xAC000 bytes (RFEJ01 0x8023DE54 creates it with 0xB0000 - 0x4000); the record sizes and sections are not decoded and the Saves page refuses the file. No JP save is on hand.
- **SAVE-09: the European save in game.** `FE10_EU.dat` is read with the US layout (same size, same writer code by the region map); no European save has been opened yet.
- **TEXT-EU: the European text table** is decoded (`fe10_message.EU_TABLE`, from the glyphs of the European fonts); 65,413 messages round-trip. Bytes 0xA0 and 0xE0-0xFF outside two-byte characters have no glyph.
- **The ten European-only natives** are catalogued from their registration (handlers named in `cmb/catalog.py`); their handlers are not traced.
- **Disc tests on EU and JP (done).** Every RD disc test runs on whichever disc `FE10_EXTRACTED` points at: `tests/corpus.py` `disc_id`/`per_disc`/`require_us` give each region its own counts and files. All pass on RFEE01, RFEP01 and RFEJ01. The suspected JP gaps were test assumptions (the effect registry test used the US record count; the class sound lists are there).
- **JP skills** have no article either (same 0x2C record, fields one byte earlier); found by the byte coverage, now decoded (`fe10data.SKILL_FIXED_JP`). Coverage places every byte on all three discs.
- **Chapter +0x18** is the `N` message key label on JP (`N0101`, relocated), null on US/EU: now the `n_messages` field. What reads it is not traced.
- **European movies** with five audio tracks are read (`thp.ThpInfo.audio_tracks`, `read_frame(track=)`); a replacement keeps the count, with the same audio in each track. Not checked in game.
- **Staff roll text** is shown in the file's own encoding (it was raw bytes before), and the European languages are listed; every ending file on the three discs rebuilds byte for byte.

## 2026-11-15: models, hub map and rect preview (parity Phase 4)

- **Rect preview on RD (done).** `rect_editor.render_fe10` reads RD layers as Path of Radiance's (same byte layouts except the 0x30-byte text box) and draws them; kind 7 is not drawn.
- **HUB-RD-01: blank hub map in game.** `hub_creation.blank_map` works on RD maps (size written after mapdata's version byte, half sizes rounded down, ground material `map_base`). Not loaded in Dolphin: check the ground draws, the avatar stands and the links work.
- **RIG-RD-01: new skeletons on RD map rigs (closed 2026-11-15).** Cause: the skeleton loader (RD `FUN_8000E9DC`, PoR `relocate_g_skeleton_bones` 0x80065F48) sets the rotate bit 0x10 on every bone with joint orient 0x40, so a joint-orient bone keeps its joint orient under a translate-only group (Micaiah's `body`, flags 0x67, mask 0x20 in `wait_1`). `engine_pose` lacked the rule, so it posed Micaiah lying down; `rig_fit` retargeted that pose and the game drew it faithfully. With the rule in `engine_pose.local_matrix`, Greil fitted onto `mikaya1` stands in Dolphin (Prologue) and the refusal is lifted. The same loader also writes each bone's own index into `+0xEC >> 20`, so the file's numbering there is cosmetic; new skeletons still copy RD's x16 to match the retail files.
- **The RD chapter jump on a fresh boot.** The jump skipped the file menu's New Game, which empties the unit lists (`FUN_8012CBF0`); the lists then held stale RAM and the chapter's group pass (`apply_chapter_player_group`, through `UnitGetByPID`) followed a garbage link. The jump now calls it, and also skips the opening movie, whose routine (`FUN_8026C118`) sends the boot script to the title. Checked in Dolphin on RFEE01 (Prologue boots in about 30 s).

## 2026-11-15: runtime traces (parity Phase 5)

- **SUP-RD-255: the RelianceData marker byte (closed, inert).** A read watchpoint over the whole loaded RelianceData table (Dolphin GDB stub, about 10 minutes of the Prologue with the Micaiah/Edward 255 pair on the map, two support-gain passes, 59 partner-slot lookups) caught nine reading instructions, in `load_reliance_data` (0x801198C8), `calculate_support_growth_tier` (0x801197F4, the speed byte at entry +5) and `find_support_slot_by_unit` (0x8012E9B4). None reads entry +4. With the earlier static search (no reader), the marker is inert: the app keeps it, labelled unused.
- **EXT-RD-01: extended flags in the save (closed, not portable as data).** `save_read_data_stream` (0x8024BED8) reads the sections in a fixed order; the tag check `FUN_8008A518` returns a result nobody uses, and no section has a length, so an inserted section shifts every later read. Bytes after `DEBUG` are never read and the writer does not write them back. Extended flags would need a main.dol patch to the save writer and reader.
- **Hub `0x803CA870 +0x16`** was not traced: the Arrive problems it was for have not come back since PR #25.

## 2026-11-15: in-game checks (parity Phase 7)

Run unattended in Dolphin: the Prologue booted with the chapter jump and no input, screenshots compared with a retail run taken the same way.

- **Placement mirror and sub-tile offsets: work.** Every small prop of `bmap0101` with the mirror bit set and `offset_x` +32: the market stall's cloth panels swap ends, the pack animals face the other way, and the stall, animals, crates and well each move about half a tile. Not compared pixel for pixel with the app's map preview.
- **Water flag 0x20: is the water pass.** Cleared on `bmap0101`, the canal loses its textured, animated water and shows flat grey.
- **Rig round trip on the archer: same in game.** `ymu/archer1` through the rig kit and Replace rig (same armature), shown in Micaiah's place: the same pose and look as the retail archer there.
- **Staff roll: edits show.** An edited title and first line, shown with `StaffRoll()` from the opening. A heading on a line that also has a role and name is drawn over them on the same row (lesson 73 says so).
- **Fitted skeletons (RIG-RD-01)** were checked earlier the same day.

For someone at the controller: `tools/session_playtest/rd_check_scenarios.py` (`build --set rdcheck`): Play from the Saves page, an event flag through the game's own save, a support edit at the C threshold, the Silver Army name on 4-1, a blank hub map, the paired model after a rig round trip.

## 2026-11-15: follow-ups

- **HUB-RD-01: a hub on a blank map (fixed, checked in Dolphin).** Create hub's blank map was built from the template's `map.cmp` and written over Add chapter's renamed copy, so it kept the template's names (`bmap0101.gs`, `bmap0101:mapdata`). The game finds a map's sections and models by the map folder's name, so the hub loaded with no ground and an Obstacle terrain grid. The blank map is now renamed like Add chapter's copy (also on Path of Radiance). Radiant Dawn's `map_base` material draws its texture and ignores the material colour, so a plain-colour ground carries its colour in an 8 x 8 RGBA8 texture. In Dolphin the hub chapter (jumped into directly) shows the green ground and Plain terrain under the avatar. Following the hub's links is in the rdcheck package (R5).
- **Map wrap fields (checked in Dolphin).** The turn process (pointer at `0x8037A010`, function `0x8013E77C`) starts the wrap at each phase change: `update_map_wrap_offsets` then moves the offsets by the steps over the duration, shifting the terrain lookup. On `bmap0201` (2-P, over moving clouds) the tile under Elincia reads Cloud (+15 avoid) with retail wrap and Sky with wrap off. Wrap turned on for the Prologue map shows nothing: it has no `map_move` layer to move.
- **European and Japanese discs in Dolphin.** The chapter jump (itself a ported Game Code entry) boots both discs straight into the Prologue. Fog of war and the computer-played player phase showed no visible difference without input, so no other patch effect has been seen on them yet; a story flow edit needs a chapter's end, which waits for input.
- **SAVE-08: the Japanese file (structure from code).** `FE10_JP.dat` is the 0x4000 system record and seven 0x18000 records at 0x4000 + n x 0x18000 (the file seek at RFEJ01 0x8023F4B4 matches US 0x80248800). The US checkpoint bank (0x94000 + n x 0x18000, US 0x80249FF4 and three more functions) has no Japanese counterpart, so record 6 is probably the one checkpoint. A JP save made through `SaveMenu()` in an unattended run did not open the save menu; the file is still refused until a real one confirms the records.

## 2026-11-15: files with no tool (RD plan Phases 1-2)

- **Saves: copy and remove units (done).** `SaveRecord.copy_unit` / `remove_unit` and the Units tab's two buttons. A copy goes to the first empty slot with its deployment link and support partner cleared; a unit another unit links to cannot be removed. Not loaded in Dolphin.
- **Free camera rotation on the analog stick (done).** `rd.camera.free` also lifts the three limits of `map_camera_stick_update` (0x80131628); region table regenerated (RFEP01 139/139, RFEJ01 138/139). Not checked in Dolphin.
- **Coverage on RD.** `.ga` footers are a chain of `(slot, block, next)` descriptors (`animation.fe10_footer_chain`): 13,960 animations no longer fail, and the open part is the slot blocks without a reader (**GA-RD-01**: slot 13 about 25 MB in 429 files; slots 5, 6, 9, 0, 8, 7, 10-12 a few hundred KB). RD `map.bin`, rect layouts, `StaffRollData.bin`, `FE10Growth.cms` and `FE10Effect.cms` have field rules; **MAP-RD-07**: `mapdata` extra-flag bits 0x02/0x40/0x80 of the low byte are set on RD maps and not traced. FE10Battle rows stay open (the reader keeps them raw, GFX-04). The eleven other `Fonts/*.cms` are the font format of `system.cms` and are placed too. Full US run after this round: leaf bytes undecoded or unclassified 3.85 % (was 16.6 %), no handler failures; the only files without a handler are `system/HomeButton/*` (the Wii's Home menu, out of scope).
- **New codecs, each byte-identical on RFEE01, RFEP01 and RFEJ01, each with an Assets page:** `pool_file` (the shared sorted-pool writer), `fe10_dictionary` (Glossary), `fe10_conversation_room`, `fe10_epilogue` (Endings), `fe10_intro` (Class Introductions; pictures on Class Intro Pictures), `fe10_captions` (Movie Subtitles, US/EU only; pictures on Subtitle Pictures), `fe10_gmap_curve` (World Map Routes), `wii_banner` (Wii Banner). Readers: glossary 0x802639D0/0x80263AB4/0x8025F6B8 and the chart drawers 0x802652DC/0x80265574/0x80265840; Conversation Room 0x8027CE60; endings 0x8027163C; intros 0x8026A9D4; captions 0x800D1D14 and the four caption states; routes 0x8018277C/0x80182D24/0x80181470. Wiki: `formats/rd-table-files.md`, `rd-world-map-routes.md`, `wii-banner.md`.
- **Still open in these files:** the glossary terms' picture names; the route drawer's exact interpolation (the preview uses a cubic Hermite). None of the edits were loaded in Dolphin.
- **Leftover files identified.** `FE8Data.bin`: Path of Radiance's tables with symbols renamed (`PersonData8`, `DB8Head`, `SI8_`), read by the file menu's inherit option (0x801959A0, `FM_Q_INHERIT`) to carry a PoR clear save over; coverage now places it with the PoR rules. `client.bin`: a GBA program (title `FIREEMBLEM6`, code `AFEJ01`), close to PoR's, named nowhere in RFEE01. `zzzzzzzz.zzz`: 32 KiB of zeros named nowhere (disc filler).

## 2026-11-16: Game Code rows and saves (RD plan Phases 3-4)

- **Class critical bonus (done).** `build_combat_unit_derived_stats` adds `FUN_8010EF98` (GameData +0x60, one s16 per difficulty; called only from 0x8002F838) to a SID_CRITRISE unit's critical. `rd.combat.class_crit_multiplier` rewrites the getter's tail (indices stored pre-doubled, the freed word multiplies the bonus). The Wrath bonus already had a row (`rd.skill.wrath.crit_bonus`). In retail RD no class or character has SID_CRITRISE and the bonus is 0 on all three discs: the row only matters after a data edit.
- **Promotion.** RD's per-character rule is the SID_EVENT_CC skill: the class-change natives need it and the item predicate `FUN_8011FF28` refuses it. `rd.promotion.story_units_use_items` lifts the item refusal (JP site placed by hand, 0x8011867C). Promotion (`FUN_8011FFD0`) grants no item, so PoR's tome row has no RD counterpart; it does swap Shove for Smite unless the unit has Tackle.
- **Animation (done).** The battle presentation is chosen in `FUN_8002C86C` (bit 31 of the battle flags +0x15EC: map battle when set). `rd.anim.ally_npc_battles` drops the player-side requirement (0x8002CB68) and the non-player "On means map" rule in `FUN_801220A0` (0x801221CC). `rd.anim.speed` scales the global animation speed (0x804CA040) where the actor timer `FUN_800081D4` reads it, through a cave stub at +0xC00. The animation setting is the top two bits of the game-state word: 0 gives the animated scene, 3 takes each unit's own setting (unit +0x10C), 1 and 2 both give the map battle here (other callers single out 2).
- **Developer tools: none in retail.** `DebugDisplayCtrl` is a stub returning 1; there are no Kaneko/Akiyama/Murakami menus, no meters and no development title. The leftovers are a debug deployment loader (`FUN_80063858`, `zmap/debug/dispos_c.bin`, gated by system bit 49) and the save's `DEBUG` section. The chapter jump stays internal, as on Path of Radiance, driven by Play in Dolphin.
- All new rows pass `game_code.verify` on RFEE01, RFEP01 and RFEJ01; region table RFEP01 145/145, RFEJ01 144/145. **None checked in Dolphin.**
- **SAVE-06: the system record named.** Clears and unlocks (+0x1C: bits 0-3 cleared on Easy/Normal/Hard/Maniac from `FUN_80245614`, bit 5 the full opening, bit 4 seen on cleared files with no reader found, bit 49 the debug deployment), characters met (+0x24, `FUN_80245104` on unit creation), conversations seen (+0x34, 768 bits by registration order, `FUN_8024519C`/`FUN_80245368`), Sound Room tracks (+0x94, `FUN_800CD7F4` as the BGM callback), the four glossary sets (128/64/64/64 bits; the Phase 2 capacities 160/96/96/80 were wrong and are fixed), the glossary view (+0xCC), 30 clear records (+0xDC: game id, difficulty, playthrough byte, character, total turns, u64 time total; filled by `FUN_800434A0`), language (+0x3AC, `GetLanguage`), the checkpoint's file (+0x3AD, `_intr`). Bit sets are big-endian words; the Saves page now numbers bits as the game does.
- **SAVE-08 and SAVE-09 closed 2026-11-16 (Phase 6).** With the pad driver fixed, the European and Japanese games made a file from a new game in Dolphin: the magics carry the region letter (`FE10ESYS`/`FE10EDAT`, `FE10JSYS`/`FE10JDAT`; the US file is `A`), which the codec rejected before; the Japanese file is the US layout cut after the first checkpoint record (records 0-5 files, record 6 at 0x94000 the checkpoint, not seen written). Both files, with Micaiah's level set to 9 by `set_unit_state`, loaded in their game and showed level 9 in 1-1's unit list. `save_file_fe10` now reads all three; save-based Play in Dolphin accepts the Japanese size.

## 2026-11-16: in-game checks (RD plan Phase 6)

- **Pad driver fixed.** Radiant Dawn reads the emulated Wii Remote held sideways (2 OK, 1 Cancel, + Conditions, Wii A map menu), not the GameCube pad: GameCube presses reached Dolphin (a hotkey bound to the same key fired) and the game ignored them. `tools/dolphin_input.py` binds spare DirectInput keys (extended scan codes E0 11-17 and others) to both controllers with background input on, presses them, screenshots the render window and saves/loads states. The earlier "plain opening" test trees skip the player phase (their short Opening0 lacks something the real one does), so input tests use the real Prologue.
- **Chapter jump:** now runs the chapter-state init (`0x80061098`) like every file-menu outcome; checked on all three discs. Whether the missing call caused anything visible was not shown.
- **Checked in Dolphin:** class critical multiplier (Micaiah with SID_CRITRISE, bonus 10, x3: Crit 4 -> 34) on RFEE01, RFEP01 and RFEJ01; the movie subtitle edit on RFEE01; SAVE-08/09 (see the save section); the system record's cleared bits unlocking Extras (EU); the Conversation Room chapter list order (EU).
- **Also checked (second pass):** `rd.promotion.story_units_use_items` (EU: Micaiah, Light Mage Lv 10, used a Master Seal and became a Light Sage; SID_EVENT_CC sits on the Hero, Rogue, Light Mage and Light Sage classes, no character has it); MAP-01 light and fog on `bmap0101` (light set 1's model colour red: buildings, props and units red, ground unchanged; red fog 5-20: the screen red). The shader passes are not checked.
- **Class introductions (checked, EU):** they are the title screen's idle *Unit Profile* demo (GameController label 0x30 starts `E_IntroProc` through 0x8026B958), not Extras. A record given another class's picture and description showed that name card ("Fighter") and text over its own unit; the picture field is the class-name card. +0x28 at 600 did not visibly lengthen the scene. Setting unlock bits 4 and 6-15 added *PoR Support Archive* to Extras (which bit was not isolated).
- **Animation speed (checked, EU):** with `rd.anim.speed` at 0.25 the title demo ran far slower: over the same ~70 s of screenshots retail reached the 10th class and the slowed game the 4th. The name cards' fades slowed too, so the global speed value drives more than 3D actors.
- **Ally/NPC battles (checked, US):** on the real Prologue with one bandit moved to army 2 and the player phase skipped, the patched game played the green bandit's fight with a red bandit as an animated Bandit-vs-Bandit scene; retail showed the same Other Phase on the map only.
- The map menu's Guide is the tutorial browser; the glossary is a base screen (Info), so checking it needs a file that reaches a base.
- **Glossary (checked, EU):** reached by jumping into 1-4 with `gf_complete` set at the end of its opening; the chapter ends and the game goes on to the base before 1-5, where Library holds Records, Glossary and Character Tree. The six people 1-4's scripts unlock are listed. With `dictionary.bin` edited, the Daniel/Jorge relation showed the new label ("Siblings") in the new colour (0 = green, 2 = red), and Daniel's portrait moved 80 px left; the line image stayed, its position being a separate field. Jumping straight into a chapter with the resume byte set to 2 (preparations) left a black screen in 1-5.
- **Endings: not reached by a jump.** Jumping into `C0407e` with an instant win plays the ending movie and slideshow, then Dolphin stops on an invalid read of 0xEC (RFEP01 PC 0x8026D384 = RFEE01 0x80287804). That is `FUN_80287358`, which `register_game_clear` (0x800434A0) calls for the clear record's character: it sorts the units of the player forces by the u16 at unit +0x384 (ties to the higher character number) and returns the last one's PersonData, with no check for an empty list. A jump starts with no army, so the list is empty. A real playthrough always has units; checking the epilogue needs a file that reaches the Endgame with its army.
  With that call replaced by `li r3,0` in a test build (the caller then uses character 0), the ending reaches `EpilogueProc` and stops on a read from 0 in the message reader (RFEP01 0x80256040 = RFEE01 0x8026FF20, `FUN_8026FE48`), with the retail `FE10Epilogue.bin` as well as the edited one. Jumping into 4-E-4 instead, or deploying `bmap0407e_mikata_c` before the auto-win, did not give the game an army.
  **Checked on a real save (RFEE01, 2026-11-17):** the chapter sweep's save made after the Endgame (`tools/chapter_sweep`, chapter 55 = the Finale) plays the retail ending through to the title with no crash. With `FE10Epilogue.bin` edited so Micaiah's entry points at `MEP_ALIVE_LEONARDO` and has no partner ending, her ending card shows Leonardo's text under her own title and portrait, and the partner box stays empty.
- **Still open in game:** Wii banner, `mapshader` passes and the prop flag bits (MAP-04).


## 2026-11-18: byte coverage of the whole US disc

Measured with `python -m fe_modding.formats.coverage` on RFEE01 (movies `.thp`, music `.stm` and the two `.brsar`
left out; every other file walked). Leaf bytes undecoded or unclassified: **27.99 MB of 2.07 GB (1.35 %)**, down
from 31.17 MB (1.51 %) before this change. GFEE01 for comparison: 74,572 bytes (0.005 %).

- **Field rules for FE10Battle, FE10Anim and FE10Conversation.** Their records were counted as opaque blobs
  although the app reads them. Labels, counts, the camera arrays, the variant matrix and every field named in
  `fe10_battle*`/`fe10_anim`/`fe10_conversation_data` are now decoded; each byte left is named by its table and
  row offset. Left open: **FE10BUnit +0x40..+0x14B** (268 bytes per row, 64,320 bytes), FE10BCamList +0x08,
  FE10AnimData +0x10..+0x17, FE10AnimHeader +0x0A flags, FE10AnimMotion +0x08 flags, FE10BWeapon +0x21..+0x23,
  CONV_INFO_DATA +0x2C, and smaller runs in the camera, SFX, setup and skill tables.
- **The Wii HOME Menu (`system/HomeButton/`).** Nintendo's HOME button library, not game data: U8 archives of NW4R
  layouts (`RLYT`), animations (`RLAN`) and a font (`RFNT`), TPL textures, MIDI songs, `home.csv` (UTF-16 messages)
  and `config.txt`. The U8, NW4R and MIDI containers are now walked. Left open: the menu's sound banks
  (`.pcm`, `.wt`, `.bwav`, 423,719 bytes).
- **What is left, by size:** `.ga` footer slot blocks (26.8 MB, GA-RD-01); `.gs` model fields without a reader or
  with an unproven meaning (1.7 MB); the HOME Menu sound banks (424 KB); `sound_data` cue parameters and `SND_*`
  tables (501 KB); `map.bin` fields without a reader (106 KB); FE10BUnit +0x40 (64 KB); `client.bin` (18 KB).

## 2026-11-18: `.ga` footer slots (GA-RD-01 closed)

Every Radiant Dawn compact-footer slot now has a reader, found in RFEE01 `main.dol` by the slot number each
lookup compares (`animation.FE10_FOOTER_SLOT_NAMES`):

| Slot | Content | Reader in `main.dol` | Codec |
|---|---|---|---|
| 0 | bone visibility: track "mode" is the bone index, value 0 scales the bone to zero | `0x8000db10` | `read_material_tracks` |
| 1, 2, 3 | same table shape, extra fields read (block +2, key +2/+3), meaning not traced | `0x8000bf68`, `0x8000c3c4` | `read_material_tracks` (plausible) |
| 5 | event track: key = u16 frame, u8 pad, u8 count, then `(u16 code, s16 parameter)` pairs | `0x80009bc8`..`0x8000a22c`, playback `0x800081d4` | `read_fe10_event_block` |
| 6 | material alpha (8-bit) | `0x8000ab6c` | `read_material_tracks` |
| 7, 14, 15 | material colour, RGB565, multiplied into the material colour | `0x8000a838` | `read_material_tracks` |
| 8, 9 | texture translation U, V (V negated) | `0x8000ae38`, `0x8000b100` → `PSMTXTrans` in `0x80012f00` | `read_material_tracks` |
| 10 | texture rotation about Z | `0x8000b3c8` | `read_material_tracks` |
| 11, 12 | texture scale U, V | `0x8000b690`, `0x8000b958` → `PSMTXScale` | `read_material_tracks` |
| 13 | particle emitter table, the same as PoR's slot 8, plus +0x1C bone index and draw-flag bit 0x10 (min/max of stage start frames) | setup `0x8001528c`, relocation `0x800151ec`, update `0x800159xx` | `read_particle_table_layout(data, block)` |

Header byte 8 is the loader's footer switch: `0x8000bc20` clears the footer word when it is 0.

Full US run with these rules (movies and the two `.brsar` left out as before): leaf bytes undecoded or
unclassified **1.21 MB of 2.07 GB (0.059 %)**, down from 27.99 MB (1.35 %); no handler failures. Animations went
from 26.8 MB open to 55 KB undecoded and 2.26 MB plausible: the particle curves' last-key-frame and stage
local-index words (1.9 MB, no runtime reader, value always matches), event codes other than 3, 4 and 0x1F
(their PoR numbering is assumed, not traced in RD), slots 1-3, and the emitter word +0x0C (2 KB). The run used a
build where header word 2's three low bytes were still counted open (50 KB); the committed rule places them.

What is left on RFEE01, by size: the HOME Menu sound banks (424 KB), `sound_data` cue parameters and unplaced
`SND_*` bytes (501 KB), FE10BUnit +0x40..+0x14B (64 KB), `.gs` bone flag bits 0x4/0x6 (60 KB), `.gs` texture +6
(34 KB), `client.bin` GBA program (18 KB), one `.tpl` (17 KB) and smaller fields.

## 2026-11-18 (2): everything else but the HOME Menu and `client.bin`

Julien's scope for 1.0 leaves out the Wii HOME Menu (`system/HomeButton`) and the GBA `client.bin`. The rest was
traced in RFEE01's `main.dol`:

- **`sound_data*.cms`**: every cue field (`fe10_sound.CUE_FIELDS`: kind, volume, pitch and divisor, pans, filters,
  sends, priority, voice limit, random pitch/volume, start delay, distance settings, Sound Room index; sound object
  update `0x80258c70`) and every `SND_*` table (`SND_TABLES`: environment emitters `0x8013a8d8`, map mixer
  `0x8013ac48`, `.ga` SFX events `0x800f14b4`, map/battle music `0x80068398`/`0x800689d4`, chapter groups
  `0x800680d0`). Two cue records per file repeat an exported cue's name and no export reaches them (no-reader).
- **`.ga` events**: codes from 1000 up are SFX cues looked up in `SND_SFX_MAYA_DATA` by the event handler
  `0x800e4b20`.
- **FE10Battle.cms**: FE10BUnit +0x40 is a 128-bit FE10BMotion set per weapon type (`0x800a7324`), +0x140 six
  FE10BCamList rows (`0x800a6f34`), +0x14 the weapon types that pick a random attack variant (`0x800beed8`),
  +0x08/+0x0C trail and aura effect IDs. FE10BWeapon +0x21/+0x22, FE10BCamFile +0x08 (`0x800a4420`),
  FE10BCamEffect +0x04 (`0x800a6d08`), FE10BSetup +0x04 (`0x800a84a4`), FE10BSFXList +0x04 are named; the
  pointers the loader writes in RAM (FE10BCamList +0x08, FE10BCamGroup +0x0C/+0x10, FE10BUnit +0x150) are zero on
  disc; FE10BCamType is loaded and never read. FE10BMotion +0x08 bits other than 0x01/0x08 stay plausible.
- **Skeletons**: bone flag 0x2 selects the curve quaternion and the skin matrix (`0x8000d1ec`, `0x8000ed5c`);
  nothing tests 0x4.
- **`.gs`**: material +4 flags (blend and z modes `0x800186c8`, the other bits cited in the rule; 0x4 only through a
  caller mask), texture +3 stage kind (`0x8001338c`), +2 texcoord slot written in RAM; texture +6 and flag bits
  0x2/0x4/0x8 have no reader in the texture setup.
- **Particles**: emitter +0x0C has no load in the particle code.
- **`window/unitranking.cms`**: table entries 13-15 repeat entry 12's header; the three images meant for them
  (headers and texels) are unreachable.

Full US run (movies and the two `.brsar` left out as before; HOME Menu and `client.bin` out of scope): leaf bytes
undecoded or unclassified **12.4 KB of 2.07 GB (0.0006 %)**, down from 1.21 MB; no handler failures (the run counted
the 60 KB of bone flag 0x4 as undecoded; the committed rule classifies it). What is left: FE10Effect flags and
parameters (5 KB), FE10Anim data/header/motion flags (2.9 KB), `.ga` curve +8 (2.4 KB, 14 files), FE10PersonGrowth
(1 KB), CONV_INFO_DATA +0x2C (404 B), `map.bin` flag bits (300 B), two `fe10 tables` fields (308 B).

European and Japanese discs, same rules (the PAL disc needed `sound_data_<lang>.cms`, `<lang>_caption_data.bin` and
its two leftover `.bat` packing scripts recognized): RFEP01 **15.2 KB of 2.54 GB (0.0006 %)**, RFEJ01 **11.8 KB of
1.85 GB (0.0006 %)**, no handler failures. The open fields are the same as on RFEE01.


## 2026-11-18: the sound archives (`.brsar`)

The two `.brsar` the earlier runs left out (`Sound/sound.brsar` and `sound_us.brsar`, 48.7 MB each; the Japanese disc
has only `sound.brsar`, and its HOME Menu sounds are `system/HomeButton/HomeButtonSe.brsar`) were counted 99.7 %
undecoded: the old handler marked only SYMB as decoded. `formats/coverage_nw4r.py` now places them with the NW4R
layouts the app's readers follow: the INFO tables (sounds with their 3D and seq/strm/wave details, banks, players,
files and their group positions, groups and their items, the player counts), and in FILE every embedded `RSEQ`
(header, MML byte-code, labels), `RBNK` (instrument tree of InstParam, range and index tables; wave infos, channels and
DSP-ADPCM states) and `RWSD` (wave sounds, tracks and note events, note infos; wave infos), then the DSP-ADPCM samples
their waves point at, in whole 8-byte frames. Reserved words and alignment are checked to be zero.

Result on all six archives (RFEE01, RFEP01: both; RFEJ01: `sound.brsar` and `HomeButtonSe.brsar`): **0 bytes undecoded
or unclassified, no handler failure**. The LFO, envelope-graph and randomizer tables are null on every vanilla note;
a file that has one gets it counted open. `tests/test_fe10_audio.py` checks the archives of the disc it runs on.

## 2026-12-01: three leftover gaps, from code

- **Conversation Room menus.** The first menu (`0x8027BC1C`) picks the order and moves through that list. Confirming builds the conversation list (state +0x24, at most 39, count at +0xC4): by chapter (`0x80275330`) every `CONV_INFO_DATA` record whose chapter equals the entry, headed by the chapter title (`0x8010B100` looks the ID up in the chapter table); by character (`0x80275598`) every record naming the PID among its seven speakers (`0x8024016C`), headed by the person's name; `OTHER` takes records with no speaker (`0x80240140`, heading `MCR_OTHER`; retail has one, C0310's townspeople). An entry with no match does nothing. The second menu (`0x8027C1B4`) plays the chosen record if its seen flag is set (`0x80272E3C`), else the miss sound. Not checked in Dolphin beyond the 2026-11-16 chapter order.
- **FE10Intro +0x28: display time in frames.** The per-class setup (`0x8026AF24`, process script at `0x80391F20`) copies it as an s16 to the scene state +0x62 and clears the counter +0x60; the per-frame step (`0x8026B0E8`, installed by opcode 0x01A) counts up to it and moves on, or leaves the demo on any button press. The stat bars draw `min(counter, 100)` (`0x8026B200`). The next record of the same group follows (`0x8026AB7C`); a demo plays one group, picked by the byte at `0x804CC038`. Checked in Dolphin (in-game check CI1, US): with 900 on every record each class took 21.1 s against retail 10.8 s (+10.3 s; 600 frames at 60 fps = 10 s), the slot's limit read 900 and its counter reached it. About 5.8 s per class is setup and fades. The 2026-11-16 try at 600 most likely edited a record of a group that demo did not play.
- **Particle S/T.** The update (`0x800158FC`) resets each particle's S/T (particle +0x20/+0x24) every frame from the emitter (mode 1 +0x0E, mode 2 +0x12, modes 4/5 +0x16/+0x18, else 1.0; x 1/64), then curve channel 3 sets both, 8 sets S, 9 sets T. The draw dispatcher (`0x80017B08`): mode 1 points `0x800170B8` (GX point size S x 6), mode 2 lines `0x80017344` (from position back along velocity x S), mode 4 billboards `0x800167B0` (quad +/-S/2, +/-T/2), mode 5 trails `0x8001762C` (ribbon width S, T history points 2-32); 0, 3, 6, 7 not drawn. RD's 11 mode-6 emitters (`EID__ONAGERSTONES`...) are therefore never drawn by this path. The reader now takes +0x16/+0x18 for mode 5 too.

## 2026-12-01: Phase 7 research backlog, static pass

Traced in RFEE01 `main.dol` from a full decompilation of the Ghidra project (11,018 functions) plus raw scans of
the DOL. Nothing here was checked in Dolphin. The app and the Ghidra project carry the names (see the end).

- **DATA-01 (no reader).** `build_person_data_table` (`0x80109DF8`) copies tail +18 to `PersonDataRuntime +0x20`
  and nothing reads it: no load of +0x20 follows a unit's character pointer (`Unit +0xEC`, 0 hits; the same scan
  finds the known +0x21/+0x22/+0x23 readers), the support partner pointer (`+0x2FC`), the number lookup
  (`0x8010B1B4`) or the table base (`0x804CB794`); the unit constructors do not copy it. Classify reserved.
- **DATA-03 (no reader).** `build_item_data_table` (`0x8010A958`) copies optional block 2 to `ItemDataRuntime
  +0x2D..+0x34` (zeroed when flag bit 1 is clear). Of the 1,237 byte/half loads at +0x2D..+0x34 in the DOL, the
  ones in item code are item-slot fields (`slot +0x2D` flag bit 6, slot stride 0x28) or other structures; none
  reads ItemData. Block 1 (+0x22..+0x2B) has its readers (`calculate_unit_strength_external_bonus` reads +0x23).
  Classify block 2 as unused exporter residue; keep preserving it.
- **TEXT-02: `01 '='` is inert.** `mess_exec_command` (`0x80149434`) consumes both bytes and returns 4 (unknown
  letter); `mess_run_until_wait` (`0x8014B650`) then draws the next byte as a glyph, so `=` changes no state and
  draws nothing. No message, caption or layout code compares a text byte with `=`. Talk-window art composition
  stays open (visual; needs Dolphin).
- **GFX-05: portrait record +0x20..+0x2E (`facedata.bin`).** +0x20 u16 flags: 0x1 eyes animate (two eye
  drawers, `0x800C5A34`), 0x2 mouth animates (`0x800C57B0`), 0x4 also register `FID_L_` (`0x800C3D30`); checked
  on all 316 records against the eye/mouth positions. +0x22 s16: menu-face image index in the face's own `.cms`
  (14; 2/8 on short sheets; -1 on 59 faces), `0x800C48A8`. +0x24 u8: 0 lets a caller's alternate-mouth request
  (face flag 0x400 -> 0x800) draw mouth frame 7 instead of 4 (`0x800C5EA4`, `0x800C4DDC`). +0x25 u8: draw depth,
  value/255 plus the slot offset (`0x800C5D90`). +0x26 s16: portrait Y offset in the unit item windows
  (`0x801E9CA8`, `0x80222E34`). +0x28/+0x2A s16: portrait X/Y offset on the ending card (`EpilogueProc`,
  `0x80270348`; X negated when mirrored). +0x2C s16: index in the Library face sheet (glossary chart
  `draw_dictionary_chart_person`, `0x802687FC`, `0x8026972C`; -1 = not in the Library). +0x2E: 0 everywhere,
  no reader.
- **GFX-05: Sound Room row word.** `+0x08` s16 is the picture scale in percent (/100 into both rect scales,
  `0x8026F630`, `0x8026D470`); `+0x0A` has no reader (0 everywhere). The app's `SoundRoomEntry.scale` is right.
- **SAVE-04: FGPT** = six s16 forge-experience counters, one per weapon type 0-5 (`0x803E9288`). Only
  `script_BMAddForgeLevel_handler` (`0x8008F968`, +50, clamp 0..4950) writes them; the save stream and three
  clears are the only other references. No reader of the value was found.
- **SAVE-04: RELD** = Path of Radiance carry-over support pairs. Added only by the clear-save inherit routine
  (`0x8026D0F8`, from `0x80248154`) with the PoR support rank (1 C, 2 B, 3 A; it also sets `FLG_8_<a>_<b>_C/B/A`);
  max 96. `calculate_support_growth_tier` (`0x801197F4`) subtracts the value from the RelianceData growth byte
  (clamp 0..4), and RelianceParam +0x0B..+0x0F give tier 0..4 +2, +1, 0, -1, -2 points: an A pair from PoR gains
  support points faster.
- **SAVE-04: `T  T` block and last word.** The 0x200 bytes are a string pool and the final u32 is its fill
  level. `script_SetRock_handler` (`0x80097F98`, via `0x800664A4`) adds a type 0x0A record (x, y, 0x0A, direction)
  whose four value bytes are the little-endian pool offset of its motion-path name; `0x80065E10` returns the
  name. `clear_special_terrain_list` resets the fill level.
- **GAME-01..08 and GFX-01..04** were not advanced in this pass. GFX-01..03 were already classified (see the
  status table); GFX-04 and the GAME rows are runtime-behaviour tracks that need controlled Dolphin runs.

In the app: `fe10_faces.FaceRecord` names the portrait fields (same names as Path of Radiance's
`fe9_portraits` for +0x20..+0x27, plus `ending_offset` and `library_face`; `with_fields`), and the RD
portrait form edits them with Path of Radiance's controls. `SoundRoomEntry.set_scale` and the Sound Room
editor's Scale % field. `save_file_fe10`: `forge_experience`/`set_forge_experience` (FGPT),
`RuntimeRelation.por_rank` (RELD), `TacticalTableState.rock_path` and `ROLLING_ROCK` (`T  T`); the RD Saves
page shows forge experience on Overview, the carried-over pairs in the summary and a rock's path on Map
objects. On the 60 active records of the save corpus RELD values are only 1-3 and the one filled pool
(chapter sweep save 31) holds `2222222`-style paths, its rock record pointing at `22222222`. FE10Data's
tail +18 and item block 2 are labelled "copied, never read".
