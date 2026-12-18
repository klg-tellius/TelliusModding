"""Numbers a pack must not store: icon cells, battle-model codes, sound ids. A pack names them ``@kind:key``
(``@icon:flux``) and the target project picks a free one when the pack is installed.

Free means unused by the project as it stands (vanilla, its own edits and every installed pack, all already in its
files) and not recorded as an allocation by another installed pack. A pack being reinstalled or updated gets back
the numbers its record holds.

- **Item icons** (``window/icon.tpl`` image 0, 24 x 24 cells, 32 per row): item icon ``n`` is cell ``n + 96`` and
  the item stores ``n`` in one byte. A number is used when an item names it or its cell has any visible pixel (the
  sheet has pictures no item uses). When the sheet is full it grows by one row (:func:`grow_sheet`); the game reads
  the taller sheet (checked in Dolphin with the dark tomes, 768 x 240).
- **Skill icons** (image 1, 32 x 32 cells): skill icon ``n`` (1-255) is cell ``n - 1``; 0 means none.
- **Battle-model codes**: ``zu/<code>`` folders, cut to 4 characters by the job-list lookup (:func:`free_battle_code`).
- **Sound ids**: the MusyX sound ids ``gcfesnd.bin``'s SFX cues name (:func:`used_sound_ids`).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

import numpy as np
from PIL import Image

from ..formats import fe8data, icons, tpl
from .pack import PackError

ICON_TPL = "files/window/icon.tpl"
ZDBX = "files/zdbx.cmp"
SOUND_TABLE = "files/Sound/gcfesnd.bin"


@dataclass(frozen=True)
class Sheet:
    """One icon image of ``icon.tpl``: how a stored icon number maps to a cell."""

    name: str
    image: int
    size: int
    low: int  # smallest icon number
    high: int  # largest (one byte)
    to_cell: Callable[[int], int]

    def cell_box(self, cell: int) -> tuple[int, int, int, int]:
        row, column = divmod(cell, icons.COLUMNS)
        return column * self.size, row * self.size, (column + 1) * self.size, (row + 1) * self.size


SHEETS = {
    "item": Sheet("item", icons.ITEM_IMAGE, icons.ITEM_CELL, 0, 255, lambda n: n + icons.ITEM_FIRST_CELL),
    "skill": Sheet("skill", icons.SKILL_IMAGE, icons.SKILL_CELL, 1, 255, lambda n: n - 1),
}


def sheet_of(name: str) -> Sheet:
    if name not in SHEETS:
        raise PackError(f"An icon sheet is one of {', '.join(SHEETS)}, not {name!r}.")
    return SHEETS[name]


def _images(data: bytes) -> list[Image.Image]:
    return [image.convert("RGBA") for image in tpl.read_tpl_images(io.BytesIO(data))]


def visible(image: Image.Image) -> np.ndarray:
    """RGBA pixels with every transparent pixel zeroed (the colour behind alpha 0 is never seen)."""
    array = np.asarray(image.convert("RGBA")).copy()
    array[array[..., 3] < 128] = 0
    array[array[..., 3] >= 128, 3] = 255
    return array


def same_picture(a: Image.Image, b: Image.Image, tolerance: int = 8) -> bool:
    """Whether two icons look the same once encoded (RGB5A3 palettes keep 5 bits per channel)."""
    if a.size != b.size:
        return False
    return bool(np.abs(visible(a).astype(int) - visible(b).astype(int)).max() <= tolerance)


def cells(data: bytes, sheet: Sheet) -> int:
    return icons.cell_count(_images(data), sheet.image, sheet.size)


def cell_picture(data: bytes, sheet: Sheet, number: int) -> Optional[Image.Image]:
    return icons.cell_image(_images(data), sheet.image, sheet.to_cell(number), sheet.size)


def used_icons(sheet: Sheet, tpl_data: bytes, game_data: bytes) -> set[int]:
    """Icon numbers a record names or whose cell has a visible pixel."""
    fe8 = fe8data.read_fe8data(game_data)
    used = {i.icon for i in fe8.items} if sheet.name == "item" else {s.params[0] for s in fe8.skills if s.params[0]}
    image = _images(tpl_data)[sheet.image]
    alpha = np.asarray(image)[..., 3]
    for number in range(sheet.low, sheet.high + 1):
        cell = sheet.to_cell(number)
        left, top, right, bottom = sheet.cell_box(cell)
        if bottom <= image.height and alpha[top:bottom, left:right].max() >= 128:
            used.add(number)
    return used


def find_picture(sheet: Sheet, tpl_data: bytes, picture: Image.Image) -> Optional[int]:
    """The lowest icon number whose cell already shows ``picture``."""
    images = _images(tpl_data)
    target = picture.convert("RGBA").resize((sheet.size, sheet.size), Image.LANCZOS)
    if not visible(target)[..., 3].any():
        return None
    for number in range(sheet.low, sheet.high + 1):
        found = icons.cell_image(images, sheet.image, sheet.to_cell(number), sheet.size)
        if found is not None and same_picture(found, target):
            return number
    return None


def free_icon(sheet: Sheet, tpl_data: bytes, game_data: bytes, reserved: Iterable[int] = ()) -> int:
    taken = used_icons(sheet, tpl_data, game_data) | set(reserved)
    for number in range(sheet.low, sheet.high + 1):
        if number not in taken:
            return number
    raise PackError(f"Every {sheet.name} icon number ({sheet.low}-{sheet.high}) is taken.")


def grow_sheet(tpl_data: bytes, sheet: Sheet, cell: int) -> bytes:
    """``icon.tpl`` with ``sheet``'s image made tall enough to hold ``cell`` (whole rows of blank cells added).

    The file is rebuilt as C8 with one palette per image; every old pixel decodes as before (checked)."""
    infos = tpl.read_tpl_image_info(io.BytesIO(tpl_data))
    images = _images(tpl_data)
    image = images[sheet.image]
    rows = cell // icons.COLUMNS + 1
    if rows * sheet.size <= image.height:
        return tpl_data
    if any(info.format != tpl.FORMAT_C8 for info in infos):
        raise PackError("The icon sheet is not a C8 texture; it cannot be grown.")
    tall = Image.new("RGBA", (image.width, rows * sheet.size), (0, 0, 0, 0))
    tall.paste(image, (0, 0))
    grown = list(images)
    grown[sheet.image] = tall
    out = tpl.build_c8_tpl([([im], [info.wrap_s]) for im, info in zip(grown, infos)])
    back = _images(out)
    for old, new in zip(images, back):
        if not (visible(new.crop((0, 0) + old.size)) == visible(old)).all():
            raise PackError("Growing the icon sheet would change existing icons (too many colours).")
    return out


def draw_icon(tpl_data: bytes, sheet: Sheet, number: int, picture: Image.Image) -> bytes:
    """Put ``picture`` in icon ``number``'s cell, growing the sheet first when the cell is past its end."""
    cell = sheet.to_cell(number)
    tpl_data = grow_sheet(tpl_data, sheet, cell)
    return tpl.replace_region(tpl_data, sheet.image, sheet.cell_box(cell), picture.convert("RGBA"))



def shows_picture(tpl_data: bytes, sheet: Sheet, number: int, picture: Image.Image) -> bool:
    """Whether icon ``number`` shows ``picture``, as drawn there: a palettised sheet maps colours it lacks to its
    nearest palette entries, so the cell is also compared with ``picture`` encoded into it."""
    shown = cell_picture(tpl_data, sheet, number)
    if shown is None:
        return False
    if same_picture(shown, picture):
        return True
    encoded = cell_picture(draw_icon(tpl_data, sheet, number, picture), sheet, number)
    return encoded is not None and same_picture(shown, encoded)

# --- battle-model codes and sound ids --------------------------------------------------------------------------


def used_battle_codes(zdbx_cmp: bytes) -> set[str]:
    """Battle-model codes in ``zdbx.cmp`` (``zu/<code>.dbx``), as the 4-character keys the job list compares."""
    from ..formats import zdbx
    codes = set()
    for name, _data in zdbx.read_zdbx_files(zdbx_cmp):
        lower = name.lower()
        if lower.startswith("zu/") and lower.endswith(".dbx") and not lower.endswith("_prm.dbx"):
            codes.add(lower[3:-4][:4])
    return codes


def free_battle_code(wanted: str, used: Iterable[str]) -> str:
    """``wanted`` (cut to 4 characters) if no model uses it, else its first 3 characters and a digit or letter."""
    used = {u.lower()[:4] for u in used}
    stem = "".join(c for c in wanted.lower() if c.isalnum())
    if len(stem) < 3:
        raise PackError(f"A battle-model code needs at least 3 letters or digits, not {wanted!r}.")
    if stem[:4] not in used and len(stem) >= 4:
        return stem[:4]
    for tail in "0123456789abcdefghijklmnopqrstuvwxyz":
        code = stem[:3] + tail
        if code not in used:
            return code
    raise PackError(f"No free battle-model code starts with {stem[:3]}.")


def used_sound_ids(gcfesnd: bytes) -> set[int]:
    from ..formats import gcfesnd as G
    return {cue.sound_id for cue in G.read_sfx_cues(gcfesnd)}
