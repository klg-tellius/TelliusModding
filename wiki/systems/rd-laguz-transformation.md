---
id: "rd-laguz-transformation"
title: "Laguz Transformation (Radiant Dawn)"
description: "Two linked classes, a 0–30 gauge and a ×2 on six stats: how a Radiant Dawn laguz gets stronger when it transforms"
games: ["radiant-dawn"]
section: "systems"
article_type: "system-reference"
tags: ["Balance","Combat","Radiant Dawn"]
aliases: []
status: "published"
last_reviewed: "2026-11-30"
sources: ["tellius-archive-research"]
cms_collection: "systems"
source_path: "systems/rd-laguz-transformation.md"
---
# Laguz Transformation (Radiant Dawn)

*Two linked classes, a 0–30 gauge and a ×2 on six stats: how a Radiant Dawn laguz gets stronger when it transforms*

As in [Path of Radiance](./laguz-transformation.md), a Radiant Dawn laguz has two classes linked to each other, a human form and a beast form, and transforming swaps the unit's active class for the other one. Unlike Path of Radiance, the beast form does not get its power from higher class bases: the game **doubles** six stats while the unit is transformed. <span class="confidence confidence--confirmed">engine</span>

## The two classes

Each tribe is a pair of class records whose **Other form** fields point at each other: `JID_BEASTTRIBE_L` (human) and `JID_LION` (beast), `JID_KINGLION` and `JID_LION_CA` for Caineghis, and so on. On the US disc the two records of a pair have the **same bases**. The beast record's Str, Mag, Skl, Spd, Def and Res caps are exactly double the human record's (the Lion's Str cap is 24 in human form, 48 in beast form); the HP and Luck caps are the same. The beast record also adds `SID_LYCANTHROPE` (the transformed state) to its class skills, a beast, bird or dragon sound class, and one or two points of Movement. Both records name the same innate weapon. <span class="confidence confidence--confirmed">engine + data</span>

## How a stat is computed

Strength, Magic, Skill, Speed, Defense and Resistance all follow the same steps:

1. Add the character's personal base, the unit's level-up gains and the **active** class's base, and cap the sum at the active class's cap.
2. If the unit is transformed, multiply by 2 (by 1.5 in the fixed half-transformed state used by Halfshift).
3. Cap the result again at the active class's cap.
4. Add bonuses from equipment, skills, commanders and biorhythm. These come after the multiplier, so they are never doubled.

Luck goes through steps 1 and 4 only, and HP is never multiplied. <span class="confidence confidence--confirmed">engine</span>

| Example (Lion) | Human form | Beast form |
| --- | --- | --- |
| Class base Str | 19 | 19 |
| Class cap Str | 24 | 48 |
| A unit with +1 personal Str, no gains | 20 | (1 + 19) × 2 = 40 |
| The same unit holding a +2 Str item | 22 | 42 |

Because the class base comes from the active class, the two forms' bases are independent: raising the human class's Strength base changes the human form and nothing else. Personal bases and level-up gains belong to the unit, so they count in both forms and are doubled in the beast form.

## The gauge

The gauge is a byte from 0 to 30. Each character has its own starting value and four signed amounts: per turn and per battle in human form, per turn and per battle in beast form (cats: +10 and +15 untransformed, −5 and −4 transformed). A human-form unit transforms when the gauge reaches 30 and a beast changes back at 0. Fixed beasts, fixed half-beasts and royals always report a full gauge. Transforming also caps current HP at the new form's maximum. <span class="confidence confidence--confirmed">engine</span>

## Skills in each form

The unit's skill set includes its class skills, and it is rebuilt when the class changes. A skill listed on the beast class is therefore active only while the unit is transformed, and one listed on the human class only while it is not. Skills a unit learned personally stay with it in both forms. <span class="confidence confidence--strong">engine</span>

## Modding

| Goal | How |
| --- | --- |
| Stronger human form, beast form unchanged | Raise the human class's bases **and caps** in Game Data › Classes (the human caps are half the beast caps, so higher bases are clipped otherwise) |
| The same flat bonus in both forms | An item or a skill with a stat bonus (added after the multiplier) |
| A bigger or smaller transformation | Game Code › Laguz transformation › **Transformed stat multiplier** (1–4, vanilla 2); **Halfshift stat multiplier** for the half-transformed state |
| Path of Radiance-style transformation | Set the multiplier to 1 and give each beast class its own higher bases and caps |
| Skills only while transformed | Add them to the beast class's skill list |
| Faster or slower transformation | The character's gauge amounts in Characters |

A class edit applies to every unit of that tribe. For one character, copy both classes and point each copy's **Other form** at the other.

## Limits and confidence

- The stat formula, the class data and the gauge rules are read from the US executable and `FE10Data.cms`. None of the modding recipes above has been played in Dolphin yet.
- Many learnable skills list human and untransformed-laguz class types among the classes allowed to learn them. Whether a skill given by a class bypasses that list, and whether every skill's effect works on a laguz, is not verified.
- Untransformed laguz cannot attack; the check that enforces this has not been located, so a human form that fights would need further executable work.
- The app's battle simulator always doubles and does not read the Game Code multipliers.

## Related

- [Laguz Transformation](./laguz-transformation.md): the Path of Radiance system.
- [Radiant Dawn](../meta/radiant-dawn.md): what else changed from Path of Radiance.
