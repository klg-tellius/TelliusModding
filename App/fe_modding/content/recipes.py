"""Recipes (Phase 7): operations that build a file instead of carrying it, from discs the user owns.

A pack can then hold only original work (drawn icons, stats, timings) and rebuild the rest at install time:

- ``effect.port_rd``: a Radiant Dawn ``yme/`` effect pack ported to Path of Radiance (needs the RD effect port,
  :mod:`..formats.effect_port`).
- ``effect.merge``: two effect packs played as one (``delay`` frames between them; :mod:`..formats.effect_merge`).
- ``effect.recolor``: an effect pack with its texture recoloured (``shift`` degrees, or tinted to ``hue``).
- ``icon.from_disc``: an icon cell copied from a disc's sheet, allocated like ``icon.add``.
- ``file.from_disc``: a file copied as it is from a disc (a Radiant Dawn weapon model, ``xwp/<name>/<name>.cmp``).

Inputs name where a file comes from: ``"rd:yme/EID_K_WORM.cmp"`` (a Radiant Dawn disc in the vanilla store),
``"por:..."`` (a Path of Radiance disc), or a bare path / ``"project:..."`` (the project being installed into, as
the operations before have left it, so a recipe can use a file an earlier one made). The output goes to ``path``
under ``files/``; installing twice gives the same bytes, so a second install skips.
"""

from __future__ import annotations

import io
from typing import Any, Callable, Optional

from .. import vanilla_store
from ..formats import effects, icons
from . import ops as O
from .pack import PackError, sha1

GAME_PREFIXES = {"rd": "RFE", "por": "GFE"}


def disc_sources() -> dict[str, Callable[[str], Optional[bytes]]]:
    """Readers for the discs in the vanilla store, by game (``rd``, ``por``); US discs first."""
    out: dict[str, Callable[[str], Optional[bytes]]] = {}
    stores = sorted(vanilla_store.list_stores(), key=lambda s: (s.disc_id[3:4] != "E", s.disc_id[4:] != "01"))
    for store in stores:
        game = next((g for g, prefix in GAME_PREFIXES.items() if store.disc_id.startswith(prefix)), None)
        root = store.root / "files"
        if game and game not in out and root.is_dir():
            out[game] = lambda rel, root=root: (root / rel).read_bytes() if (root / rel).is_file() else None
    return out


def read_source(state: O.State, ref: str, default: str = "project") -> bytes:
    where, _, rel = ref.partition(":") if ":" in ref else (default, "", ref)
    rel = rel.lstrip("/").removeprefix("files/")
    if where == "project":
        data = state.read(f"files/{rel}")
    else:
        if where not in GAME_PREFIXES:
            raise PackError(f"{ref}: a source is project:, rd: or por:.")
        if state.sources is None:
            state.sources = disc_sources()
        reader = state.sources.get(where)
        if reader is None:
            raise PackError(f"{ref} needs a {O.GAME_NAMES[where]} disc: add one to the vanilla store "
                            f"(File > Vanilla discs) and preview again.")
        data = reader(rel)
    if data is None:
        raise PackError(f"{ref} was not found.")
    return data


class Recipe(O.Op):
    """A file built by :meth:`produce`, written to ``files/<path>``."""

    target_kind = "file"

    @property
    def target(self) -> str:
        return str(self._require("path")).lstrip("/").removeprefix("files/")

    @property
    def rel(self) -> str:
        return f"files/{self.target}"

    def produce(self, state: O.State) -> bytes:
        raise NotImplementedError

    def _output(self, state: O.State) -> bytes:
        try:
            return self.produce(state)
        except (effects.EffectError, ValueError, KeyError, IndexError) as exc:
            raise PackError(f"{self.kind} {self.target}: {exc}") from exc

    def check(self, state: O.State) -> O.Outcome:
        try:
            data = self._output(state)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        current = state.read(self.rel)
        if current == data:
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.ADD) if current is None else O.Outcome(O.CONFLICT, f"{self.target} already exists")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data, current = self._output(state), state.read(self.rel)
        state.write(self.rel, data)
        return {"action": "added" if current is None else "replaced", "sha1": sha1(data),
                "before_sha1": None if current is None else sha1(current)}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        current = state.read(self.rel)
        return current is not None and sha1(current) == undo.get("sha1")

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        if undo.get("action") != "added":
            raise PackError("the file it replaced can only come back with the whole-file restore")
        state.delete(self.rel)

    def _name(self) -> str:
        return self.spec.get("name") or self.target.rsplit("/", 1)[-1].rsplit(".", 1)[0]


class EffectPortRd(Recipe):
    """``effect.port_rd``: ``source`` (default disc: Radiant Dawn) ported, named ``name`` (default: the output's
    file name). ``sound_map`` maps RD sound codes to PoR ones (default: the dark-magic map)."""

    kind = "effect.port_rd"

    def produce(self, state: O.State) -> bytes:
        try:
            from ..formats import effect_port
        except ImportError as exc:
            raise PackError("this version of the app cannot port Radiant Dawn effects yet") from exc
        options = {}
        if "sound_map" in self.spec:
            options["sound_map"] = {int(k): int(v) for k, v in dict(self.spec["sound_map"]).items()}
        try:
            return effect_port.port_fe10_effect_pack(read_source(state, self._require("source"), "rd"), self._name(),
                                                     **options).data
        except effect_port.EffectPortError as exc:
            raise PackError(str(exc)) from exc


class EffectMerge(Recipe):
    """``effect.merge``: ``base`` then ``extra`` (``delay`` frames later) as one pack named ``name``."""

    kind = "effect.merge"

    def produce(self, state: O.State) -> bytes:
        try:
            from ..formats import effect_merge
        except ImportError as exc:
            raise PackError("this version of the app cannot merge effects yet") from exc
        try:
            return effect_merge.merge_effect_packs(read_source(state, self._require("base")),
                                                   read_source(state, self._require("extra")), self._name(),
                                                   delay=int(self.spec.get("delay", 0)))
        except effect_merge.EffectMergeError as exc:
            raise PackError(str(exc)) from exc


class EffectRecolor(Recipe):
    """``effect.recolor``: ``source`` with its texture's hues turned by ``shift`` degrees (greys kept), or every
    colour tinted to ``hue`` degrees, named ``name``."""

    kind = "effect.recolor"

    def produce(self, state: O.State) -> bytes:
        from ..recolour import recolour_effect_pack
        if ("shift" in self.spec) == ("hue" in self.spec):
            raise PackError(f"{self.target}: give shift or hue, not both.")
        parts = effects.read_effect_pack(read_source(state, self._require("source")))
        parts, _notes = recolour_effect_pack(parts, shift=self.spec.get("shift"), hue=self.spec.get("hue"))
        return effects.build_effect_pack(effects.rename_pack(parts, self._name()))


class FileFromDisc(Recipe):
    """``file.from_disc``: ``source`` (``rd:xwp/kard/kard.cmp``) copied unchanged to ``path``."""

    kind = "file.from_disc"

    def produce(self, state: O.State) -> bytes:
        return read_source(state, self._require("source"), "rd")


class IconFromDisc(O.IconAdd):
    """``icon.from_disc``: the ``cell`` of image ``image`` in ``file`` (default ``window/icon.tpl``) on disc
    ``source`` (``rd`` or ``por``), ``size`` pixels square (default: the target sheet's), as a new icon of
    ``sheet``. Everything else is ``icon.add``."""

    kind = "icon.from_disc"
    _state: Optional[O.State] = None

    def picture(self):
        if self._state is None:
            raise PackError("icon.from_disc reads a disc while installing.")
        where = self._require("source")
        data = read_source(self._state, f"{where}:{self.spec.get('file', 'window/icon.tpl')}")
        images = icons.read_icon_images(data)
        size = int(self.spec.get("size", self._sheet().size))
        cell = icons.cell_image(images, int(self.spec.get("image", 0)), int(self._require("cell")), size)
        if cell is None:
            raise PackError(f"{self.target}: {where} has no icon cell {self.spec['cell']} there.")
        return cell

    def _with(self, state, call):
        self._state = state
        try:
            return call()
        finally:
            self._state = None

    def check(self, state):
        return self._with(state, lambda: super(IconFromDisc, self).check(state))

    def apply(self, state, *, overwrite=False):
        return self._with(state, lambda: super(IconFromDisc, self).apply(state, overwrite=overwrite))

    def still_ours(self, state, undo):
        return self._with(state, lambda: super(IconFromDisc, self).still_ours(state, undo))


O.register(EffectPortRd, EffectMerge, EffectRecolor, FileFromDisc, IconFromDisc)
O.ALLOCATING = O.ALLOCATING + ("icon.from_disc",)
