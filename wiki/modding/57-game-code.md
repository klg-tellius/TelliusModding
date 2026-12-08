---
id: "modding-game-code"
title: "Apply engine tweaks"
description: "A safe workflow for recognized executable revisions, Game Code catalog entries, parameters, byte-site detection, conflicts, focused testing, selective and full reset, and release documentation"
games: ["path-of-radiance"]
section: "modding"
article_type: "tutorial"
tags: ["Guide", "Modding app", "Game Code", "Executable", "Patches"]
aliases: []
status: "draft"
last_reviewed: "2026-10-20"
sources: ["telliusmodding-source", "tellius-archive-research"]
cms_collection: "modding"
source_path: "modding/57-game-code.md"
tutorial_kind: "task"
tutorial_track: "test-and-release"
tutorial_stage: "draft"
prerequisites: ["modding-check-project", "modding-dolphin-setup"]
verification: ["source-reviewed", "app-tested", "unknown"]
---
# Apply engine tweaks

**Route:** Tools → Game Code

## What you will make

You will change one rule of the battle engine, the speed gap a unit needs to attack twice, from 4 to 5, check what the page writes, compare the result in the Battle Simulator and in the game, and put the rule back to vanilla. At the end you can use any entry of the page, read its state, and undo it.

!!! warning "Untested in game"
    Only part of the catalog has been played in Dolphin (see [Limits and confidence](#limits-and-confidence)). Every entry is checked on the bytes of the US, PAL and Japanese builds; the game itself is the test of what it does.

## Before you begin

- Extract the disc (the page edits the extracted `sys/main.dol`). It supports the US (GFEE01), PAL (GFEP01) and Japanese (GFEJ01) builds of Path of Radiance; any other executable is listed as unrecognised and nothing can be written.
- Build and boot the unmodified project once, so you know what the vanilla rule looks like in game ([Set up Dolphin and build the game](04-dolphin-setup.md)).

## How the editor fits together

The game's rules live in its executable, `sys/main.dol`, not in a data file. Each entry of the page is one of two kinds:

- a **patch**: an on/off change made of byte edits, shown as a checkbox;
- a **value**: a number stored in an instruction or a data word, shown as a field with its unit, its vanilla value and a **Reset** button.

For each entry the catalog knows, per game version, where its bytes are and what they must be. Before writing, the page checks that the bytes there are the retail ones (or the patched ones); if they are neither, or the entry has no address in your build, it is greyed out. Nothing is ever written blind. A change is written to the extracted `main.dol` at once, kept in the project's `originals` folder the first time, and listed in **Changes this session**. A build packs it like any other extracted file.

Some entries add code: they use a small free area of the executable (a code cave) or, for the battle info window, an unused debug area. Their checkbox writes and removes that code too.

## Guided walkthrough

### 1. Read the page

<!-- screenshot 57-a-setup.png -->
<figure class="tutorial-figure" markdown="1">

[![Game Code page with the build summary card and the Chapters and Combat rules groups.](../assets/images/tutorials/screenshots/57-a-setup.png)](../assets/images/tutorials/screenshots/57-a-setup.png)

<figcaption markdown="span">**Tools › Game Code** on the unmodified project: the recognised build (*Path of Radiance (USA) · sys/main.dol*), *Identical to the retail executable*, *Vanilla: nothing changed*, then the groups of patches (checkboxes) and values (each with its vanilla value and **Reset**).</figcaption>
</figure>

Open **Tools → Game Code**. The top card says which build it recognised (*Path of Radiance (USA) · sys/main.dol*), whether the executable is *Identical to the retail executable*, and how many settings differ from vanilla (*Vanilla: nothing changed.*). **Reset everything to vanilla** is on the right.

Under it, each group has a short note and its entries. Read an entry's description before changing it: it says what the game does with the value and where it applies.

### 2. Change one value

<!-- screenshot 57-b-result.png -->
<figure class="tutorial-figure" markdown="1">

[![Game Code page with the Double-attack speed gap field at 5 next to vanilla 4 and its Reset button.](../assets/images/tutorials/screenshots/57-b-result.png)](../assets/images/tutorials/screenshots/57-b-result.png)

<figcaption markdown="span">**Double-attack speed gap** set to 5: the value is written to `main.dol` at once, the summary reads *1 setting changed from vanilla* and *Differs from the retail executable*, and the change is listed under **Changes this session**.</figcaption>
</figure>

1. In **Combat rules**, find **Double-attack speed gap** (*A unit attacks twice when its attack speed reaches the opponent's plus this (vanilla 4).*).
2. Type `5` in its field and press Enter (or use the arrows).

The page writes it at once: the card now reads *Differs from the retail executable.* and *1 setting changed from vanilla.*, and the status bar counts the change. There is no separate save.

### 3. Check the effect

1. In **Tools → Battle Simulator**, give Ike 10 Spd against Boyd (attack speed 6). With the vanilla gap of 4, Ike attacks twice. The simulator uses its own copy of the rules, not your `main.dol`; it is a reference for what the change should do.
2. Build the project and play the same fight in Dolphin. With a gap of 5, Ike needs attack speed 11 to attack twice; the forecast shows a single attack at 10.

### 4. Put it back

Press **Reset** beside the field. The value returns to 4 and the card to *Vanilla: nothing changed.* if it was the only change. **Reset everything to vanilla** does the same for every entry at once, after asking.

## Understand every control

### Page

| Control | What it does |
| --- | --- |
| Build line | The recognised version and file (`Path of Radiance (USA) · sys/main.dol`), or *Unrecognised executable*. |
| *Identical to / Differs from the retail executable* | Whether the whole `main.dol` matches the retail one, whatever made it differ. |
| Summary | How many entries are not at vanilla. |
| **Reset everything to vanilla** | Restores every entry's retail bytes (asks first). Other edits to `main.dol`, such as the story order, are not entries and are not reset. |
| Checkbox (patch) | Tick to apply, untick to restore the retail bytes. Greyed: not available in this build, or the bytes are neither retail nor patched (a conflict). |
| Field (value) | Type or step the number; the unit and *vanilla* value are beside it. Values outside the entry's range are clamped. |
| **Reset** | Restores that value's vanilla bytes. |
| **Battle window style** | In **Battle screen**: *None (game default)*, *Text lines* (the damage/hit/crit lines) or *Info window at the bottom middle*; turns one on and the other off. |

### Groups

| Group | What it changes | Entries |
| --- | --- | --- |
| **Chapters** | Split chapters | **Count supports once in split chapters** |
| **Combat rules** | The battle maths | critical multiplier, double-attack gap, Wrath bonus, single-roll hit, effectiveness multiplier, no crits, class critical multiplier (not in the Japanese build), no terrain bonus, Charisma and Horror bonus and range, support range and **Double support bonuses**, **Steal from faster units**, the weapon triangle's Hit and Atk |
| **Experience and growth** | EXP formulas | Elite multiplier, Frac90 fraction, EXP and growth cap, promoted-class level bonus |
| **Laguz transformation** | The gauge, human-form attacks | gain per turn, drain per turn while transformed, gain and drain when struck, gauge size, **Laguz attack untransformed**, **Olivi Grass and Laguz Gem** and the Olivi Grass amount (Path of Radiance); on Radiant Dawn, the **Transformed stat multiplier** and **Halfshift stat multiplier** ([Laguz Transformation (Radiant Dawn)](../systems/rd-laguz-transformation.md)) |
| **Skill activation** | Proc chances | for each of 15 skills: a scale (the chance formula times *n*/4) and a bonus added; the game caps the chance at 100 |
| **Developer tools** | Debug menus and overlays | see [Use the game's debug menus](60-debug-menus.md) |
| **Animation** | Battle scenes | **Animate ally and NPC battles**, **Animation speed** |
| **Level-up growth** | Level-ups | **Force fixed growth mode** / **Force random growth mode**, the points per growth success (random) and per level (fixed) for each stat, the fixed-growth thresholds (100, and 90 with Frac90) |
| **Promotion** | Class change | **Ike and thieves promote normally**, **Grant Fire, Thunder, or Wind on promotion**, **Three-tier promotions** (adds `SID_TIER3` and Master Crown records and text), its crown-only switch and minimum level |
| **Supports** | Support points | points per chapter, star limit |
| **Random numbers** | The random generator | **Same random numbers every boot**, **Random seed** |
| **Gold and forge** | Economy | gold cap, **Forge more than once per chapter**, Hit and Critical per forge step, **Class rings on the first playthrough** |
| **Weapons and items** | Path of Radiance weapon rules | **Damage from Might alone (nostr)**, **Bound items (bound)**, **Knife ranks**, **Beorc strikes with SID_EQUIPFANG**, **Weapon effects from other Fire Emblem games** |
| **Map and camera** | Map rules | fog on every map / off everywhere, **Bandits do not destroy villages**, **Anyone can fire placed ballistae** (Path of Radiance), unlimited reinforcement uses or the per-map limit, free and smooth camera rotation |
| **Battle screen** | Numbers shown in fights | **Damage, hit and critical in battle scenes** with its position, nudges and size, **Battle info window** (a port of FE7Dragon's FE9 Battle Info Display patch) |
| **Army phases** | Who plays each army | Player, Enemy, Other and Partner phase: played by you, by the computer, or skipped; takes effect at the next chapter |
| **Staves and status** | Radiant Dawn only | poison damage and duration, **Fixed-damage staff (IID_DAMAGEROD)** |

**Anyone can fire placed ballistae** (Path of Radiance). A ballista or onager a chapter script places on the map (`SetShooter`) can be fired only by a unit with the hidden skill `SID_SHOOT`, which the Archer and Sniper classes have. The game checks it in four places: the Shoot command, the ballista's reach added to the unit's move range, and the two computer-play shoot searches. The patch passes all four for every unit, player and enemy. Weapons with the `shootonly` property (Longbow, Double Bow, and carried ballistae a mod adds) still need `SID_SHOOT` to be equipped. In Dolphin on chapter 2 (US), with a ballista placed by the chapter script, Ike as a Lord fired it with the patch (the bandit went from 24 to 9 HP, the ballista from 5 uses to 4) and had no Ballista command without it. An enemy Fighter with the shoot AI fired it with the patch and walked up to use its axe without it. <span class="confidence confidence--confirmed">engine + in game</span>

**Laguz attack untransformed** (Path of Radiance). A laguz holds its strike (the beast class's **Innate weapon**) in its first slot in both forms, but every item check lets a laguz strike through only while the unit is transformed (`SID_LYCANTHROPE`): through the strike's `fang` property in the equip and usability checks, through the `fang` weapon type in the restriction check, and in the forecast, which hides the strike's name. The patch makes those 18 checks ask whether the unit is a laguz (`SID_ANIMALIZE`) instead, so a laguz in human form attacks and counters with its strike, using its human-form stats, player and enemy alike. Beorc still can't use a strike. The vanilla human-form battle and map models have no attack clip: the **laguz-human-attack** content pack adds them, from Radiant Dawn's human-form laguz, and turns the patch on ([Share content between projects](81-share-content.md)). <span class="confidence confidence--strong">engine</span>

On Radiant Dawn, **Army phases** has the same four choices. The game writes the controllers at each chapter start from two places in its code, and both read the page's values. In the game, Enemy phase set to **No phase** made 1-1 go straight from the player's turn 1 to turn 2, without the bandits' phase. A chapter's script can still change the controllers during the chapter with `BMSetTanto`; no retail script does.

Radiant Dawn's map controls already follow the army whose phase it is. In an Enemy phase played by you, the bandits are the units you select, move and finish with Wait, and your own units can only be looked at. The page adds three changes:

- **The button guide matches the army that acts.** Without it, the guide said "Range: On" over the bandit you can move and "Move" over your own units.
- **Player phase on Computer:** your army gets the same computer play as the enemy. Your units follow their deployment's orders (Deployment tab), and the Prologue's blue units are set to not move and not attack, so give them orders first. Without this change the game started no computer play in that phase.
- **Partner phase played by you:** the computer no longer moves the partner units you left after you end it.

With the four settings left at their defaults the game behaves as before. The first two were checked in the game on the Prologue (US). The partner change was checked against the code only, because the Prologue has no partner army.

Also on Radiant Dawn:

- **Bandits do not destroy villages** (Map and camera). Radiant Dawn's looter AI looks for a village only for units with `SID_VILLAGEDESTROY`, which the Bandit class has. With this on, it never does.
- **Second-tier level bonus** and **Third-tier level bonus** (Experience and growth, vanilla 20 and 40). A unit's effective level is its level plus this bonus; laguz get none. Combat EXP compares effective levels. So do one skill check in battle and some AI decisions, so these settings change those as well.
- **Free camera rotation** and **Smooth camera rotation** (Map and camera). Radiant Dawn's map camera, with a GameCube controller, uses the same code as Path of Radiance's: the C-stick turns it 45 degrees per push, at most one step each way. Free rotation removes the limit. Smooth rotation turns it 1 degree per frame while the C-stick is held. With both on, on the Prologue map, each push turned the camera 45 degrees further, and six seconds of holding made a full turn. These two patches change the GameCube-controller camera only, not the Wii Remote's.
- **Class critical bonus multiplier** (Combat rules). Path of Radiance's class critical bonus is still in Radiant Dawn's code: units with `SID_CRITRISE` add the Game Data row *Critical bonus with SID_CRITRISE* for the difficulty, and this multiplies it. In retail Radiant Dawn no class or character has the skill and the bonus is 0, so give a class the skill and set the bonus first. Checked in Dolphin with Micaiah given the skill, a bonus of 10 and the multiplier at 3.
- **Story-promoted units can use promotion items** (Promotion). Radiant Dawn's counterpart of Path of Radiance's Ike-and-thieves rule is a skill, `SID_EVENT_CC`: the Hero, Rogue, Light Mage and Light Sage classes have it (Ike, Sothe and Micaiah), so they promote only through the story's class-change commands, and Master Seals and Crowns refuse them. With this on the items work on them too: in Dolphin, on the European disc, a level-10 Light Mage Micaiah used a Master Seal and became a Light Sage. A later story class change still promotes them again if their new class has a promotion.
- **Animation**: **Animate ally and NPC battles** and **Animation speed**. Radiant Dawn plays the animated scene only when a player unit fights, and treats *On* as map battles for every other unit; the patch removes both rules. In Dolphin, a bandit moved to the other army fought the enemy bandits in an animated scene with the patch and on the map without it. The speed multiplies the game's own animation speed value, which every actor's animation timer reads. In Dolphin at 0.25 the title screen's Unit Profile demo ran several times slower, its name-card fades included.
- **Support conversations in the base** (Supports). Forming or strengthening a support on the base's Support screen first plays the pair's conversation, full screen, as on Path of Radiance; the retail game plays none there. The conversations are written on a character's **Supports** tab (see [Supports](13-supports.md#radiant-dawn-support-conversations-in-the-base)). Checked in Dolphin on the US disc; the European and Japanese sites are matched from its code.
- **Staves and status** (Radiant Dawn only):
    - **Poison damage (minimum)**, **Poison damage (possible values)** and **Poison duration**. At the start of its army's phase a poisoned unit loses the minimum plus a random 0 to *values* − 1 HP. Retail is 1 and 3 (1 to 3 HP), and 1 value makes the damage fixed. A poison weapon's hit lasts the duration in phases, plus one when it lands outside the target's own phase (retail 5).
    - **Fixed-damage staff (IID_DAMAGEROD)**. A staff's effect is tied to its item ID, and this patch gives one to the new ID `IID_DAMAGEROD`. Add an item with that ID in Game Data: weapon type *rod*, **Might** = the damage, **Min** / **Max range** = its range (255 is Magic / 2, as on Physic). It targets an enemy in range, always hits and removes exactly its Might in HP (forges included). There is no counterattack, weapon triangle or combat skill, since a staff is not a fight. A target left at 0 HP dies (or withdraws, for units that withdraw). The user gets staff EXP, and the animation is the Sleep staff's. Death quotes and death events are not played. The unit needs a staff rank in its character and class, and the item's name and help come from its MIID and help fields. Checked in Dolphin on the US disc: the Staff command lists the item, Might 7 took exactly 7 HP and Might 99 killed the target. The poison settings were checked there too (a fixed 10 damage, a 3-phase duration).
- Not on Radiant Dawn: the reinforcement limit (`SID_CALL` is a combat skill there, not a reinforcement call), the tome on promotion (Radiant Dawn's promotion gives no item), and the developer tools: the retail executable has no debug menus, meters or development title. `DebugDisplayCtrl` does nothing, and the only leftover is a debug deployment loader that no retail code switches on.
- The Radiant Dawn rows above are checked against the US, European and Japanese executables (the item row and the class multiplier included), not yet in the game.

**Olivi Grass and Laguz Gem** (Path of Radiance). Registers two usable items the way the game registers the Laguz Stone, `IID_OLIVI` and `IID_CHANGEGEM`; their items come from the **laguz-items** content pack. Olivi Grass adds the **Olivi Grass amount** (default 10, half the gauge) to the transformation gauge, capped at the gauge size, in either form; a full gauge in human form transforms the unit at once, as the stone does. The Laguz Gem transforms the unit and sets its runtime `SID_FIXEDBEAST` bit (Formshift), so it stays transformed for the rest of the chapter. At the next chapter's start the bit is cleared again unless the unit's class or character has the skill. Both items need a laguz, and neither can be used by a unit that already has Formshift; Olivi Grass also needs a gauge below full. <span class="confidence confidence--strong">static</span>

**Damage from Might alone (nostr)** (Path of Radiance). Teaches the item loader a new property token, `nostr`, which sets a free bit (flags A 0x10000). The damage formula then leaves out the wielder's Strength or Magic for that weapon, like Radiant Dawn's bowguns. The **rd-bowguns** pack uses it. <span class="confidence confidence--strong">static</span>

**Weapon effects from other Fire Emblem games** (Path of Radiance). Teaches the item loader five new property tokens, each on a free bit of flags A:

| Property | Effect |
|---|---|
| `nocounter` | When the wielder starts the fight, the enemy cannot strike back or double. Being attacked, the wielder fights as usual. |
| `eclipse` | A hit deals half the target's current HP, rounded down, whatever the Might; it never kills. |
| `sleephit` | A hit puts the target to sleep, as Deadeye does. Bosses are immune. |
| `devil` | A hit has a (31 − Luck) % chance to land on the wielder instead (the Game Boy Advance Devil Axe). |
| `anyone` | Any unit may equip the item, whatever its class and weapon ranks (Radiant Dawn's cards). |

The effects run after every skill proc, so Resire and Sol drain see the final damage. The combat forecast still shows the usual numbers. Reavers need no patch: the retail `revatr` property already reverses the weapon triangle (see [Combat Resolution](../systems/combat-mechanics.md)). `anyone` hooks the equip test (`check_equipment_restrictions`): an item with the bit passes before any rank is read. The **series-weapons** pack uses all six, plus `weapon.nostr` and **Knife ranks** for its Radiant Dawn weapons. The code sits over two unused MetroTRK debugger handlers, just before the block **Summon a Phantom** uses. <span class="confidence confidence--strong">static</span>

**Bound items (bound)** (Path of Radiance). Teaches the item loader the property token `bound`, which sets a free bit (flags B 0x100). Its holder cannot trade the item, send it to the convoy, store it or discard it, as with a laguz's `fang` strikes, but any unit that can use the weapon type wields it. Every menu that refuses to move a `fang` item tests flags B with a 0x200 mask; the patch widens the 17 masks that are about moving an item (the item menu's Trade and Send entries, the trade screen's item grids, the convoy send and store handlers and windows, the discard menu) to 0x300. The battle preview, the forecast and the base Equip list keep their `fang` tests. Selling is refused by the retail `valuable` property, so a bound weapon should have both. The **summoner** pack gives it to the Phantoms' weapons. The stub sits in the unused end of the MetroTRK block **Summon a Phantom** uses. <span class="confidence confidence--strong">static</span>

**Knife ranks** (Path of Radiance). Knives (weapon type 8) get ranks, stored in the unit's sword rank byte. A unit with `SID_EQUIPKNIFE` can equip a knife whose rank is at or below that byte (an empty byte counts as E; as for every weapon type, a class without `SID_HIGHER` caps at B and a promoted class at S). Knife battles add the knife's weapon EXP to that byte, and the rank-up message shows. A class with no sword letter still can't wield swords: sword use checks the class's own sword letter. A class with both letters shares one rank. A unit is normally created with a personal letter only for a weapon type its class has, so the patch also lets a `SID_EQUIPKNIFE` unit whose class has no sword letter keep its personal sword letter as its starting knife rank. The **rd-knives** pack uses it and gives Sothe and Volke starting knife ranks (D, A) that way. <span class="confidence confidence--confirmed">in game</span> (US: a knife Sage and an Assassin)

**Beorc strikes with SID_EQUIPFANG** (Path of Radiance). A strike (weapon type 9) without the `fang` property is usable by a unit that has `SID_EQUIPFANG`, as well as by a transformed laguz. Laguz strikes keep their `fang` gates. Works with or without **Laguz attack untransformed**. The **martial-arts** pack's Brawler and Grappler use it. <span class="confidence confidence--strong">static</span>

**Summon a Phantom** (Path of Radiance, Units). Adds six usable Summon items. A unit with skill 71 (`SID_EVILEYE`, unused in vanilla, from its class or character) uses one from the Item menu to call that item's Phantom onto a free tile next to it, at its own level, as a player unit that can act at once:

| Item | Phantom | Class (promoted summoner) | Holds |
|---|---|---|---|
| `IID_SUMMON` | `PID_PHANTOM` | `JID_PHANTOM` (`JID_PHANTOM2`) | `IID_PHANTOM`; the promoted class also `IID_PHANTOM_B` |
| `IID_SUMMON_L` | `PID_PHANTOM_L` | `JID_PHANTOM_L` (`JID_PHANTOM_L2`) | `IID_PHANTOM_L` |
| `IID_SUMMON_B` | `PID_PHANTOM_B` | `JID_PHANTOM_B` (`JID_PHANTOM_B2`) | `IID_PHANTOM_B` |
| `IID_SUMMON_M` | `PID_PHANTOM_M` | `JID_PHANTOM_M` (`JID_PHANTOM_M2`) | `IID_PHANTOM_M` |
| `IID_SUMMON_T` | `PID_PHANTOM_T` | `JID_PHANTOM_T` (`JID_PHANTOM_T2`) | nothing: the class's innate weapon |
| `IID_SUMMON_H` | `PID_PHANTOM_H` | `JID_PHANTOM_H` (`JID_PHANTOM_H2`) | nothing: the class's innate weapon |

A summoner with `SID_HIGHER` (every promoted class has it) calls the promoted class. The items never run out; using one ends the summoner's action. Summoning a kind again while its Phantom lives moves it next to the new summoner. In the summoner pack the tiger and hawk classes are beast forms with Formshift (`SID_FIXEDBEAST`): they arrive transformed with their claws or beak and never change back. A Phantom that dies goes back to the free unit pool (no death record, no game over), so the next Summon makes a new one at full HP; at chapter end it is removed and never reaches the base, the roster or the save. The records come from the **summoner** content pack (Summoner and Archsummoner, the Phantoms and their weapons, the items, the skill names). A class that a pack adds needs its own battle-model line, or its first battle freezes on a black screen; installing warns about it. <span class="confidence confidence--confirmed">engine + in game</span>

## Things to try next

1. **A patch.** Tick **Bandits do not destroy villages**, build, and let a bandit reach a village in Ch.1.
2. **A proc chance.** Set **Luna activation bonus** to 50 and compare how often Luna triggers in a few Dolphin fights.
3. **Battle numbers.** Choose *Text lines* in **Battle window style** and read the damage, hit and critical in a battle scene.
4. **Growth.** Tick **Force fixed growth mode** to remove randomness from level-ups while you balance a chapter.

## Interactions and precedence

- Entries are independent unless the description says otherwise. Exclusive pairs (fog on/off, fixed/random growth, the two battle window styles) turn the other off or say so.
- Game Code and Game Data are separate layers: the speed gap here applies to every unit; Spd and weapon weight come from Game Data.
- The Battle Simulator and Play use the vanilla rules of the `battle_sim` package; they do not read your `main.dol`. Their numbers show what the vanilla game would do.
- A patched `main.dol` ends up in your shared patch like any other changed file. A recipient's disc must be the same build.

## Test matrix

| Case | Setup | Expected result |
| --- | --- | --- |
| Baseline | Unmodified project | *Identical to the retail executable.*, *Vanilla: nothing changed.* |
| Intended change | Double-attack gap 5 | *1 setting changed from vanilla.*; in game, attack speed 10 against 6 no longer doubles |
| Boundary | Type 0 or a huge number | The value is clamped to the entry's range |
| Likely failure | A `main.dol` edited by another tool | Entries whose bytes changed are greyed as conflicts; nothing is written there |

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Everything is greyed, *Unrecognised executable* | Not a US, PAL or JP Path of Radiance build, or a `main.dol` changed elsewhere | Restore the original `main.dol` (it is in `originals`) |
| One entry is greyed | It has no site in this build (some exist in one version only), or its bytes conflict | Read its tooltip/description; reset the conflicting tool's change |
| The change does not show in game | The disc was not rebuilt | **Build disc**, then boot the new image |
| The game crashes after a patch | A patch interacting with another, or with an edited file | Turn patches off one by one, rebuild, retest |

## Save, build, and revert

Changes are written immediately to the project's `output/sys/main.dol` and logged in **Changes this session**; the retail `main.dol` stays in the shared vanilla files. To revert one entry use **Reset**; to revert all use **Reset everything to vanilla**. Build the disc to test.

## Limits and confidence

- Detection and writing are source-reviewed and checked on the retail bytes of all three builds (apply all, revert byte-identical). The change in this lesson was made and reset in the app (app-tested).
- Played in Dolphin on the US build: the first combat rules (critical multiplier, double-attack gap, Wrath, effectiveness, no crits, class critical multiplier, single-roll hit), the skill activation values, the developer tools and the animation entries.
- Verified on bytes only, not yet seen in game: the other combat rules, experience and growth, Laguz gauge, fog, villages, reinforcements, camera, promotion, supports, random numbers, gold and forge, the battle screen entries, split-chapter supports and army phases.

## Related tutorials and references

- Before: [Check a project and fix problems](05-check-project.md), [Set up Dolphin and build the game](04-dolphin-setup.md)
- Next: [Play and rewind a chapter in the app](58-play-chapter.md), [Use the game's debug menus](60-debug-menus.md)
- Reference: [main.dol format](../formats/main-dol.md), [Combat Mechanics](../systems/combat-mechanics.md)

---

[← Previous: Simulate and render a fight](56-battle-simulator.md) · [All tutorials](index.md) · [Next: Play and rewind a chapter in the app →](58-play-chapter.md)
