"""Content pack files (``.tcontent``): a zip with ``manifest.toml``, whole files under ``files/`` and the images and
other inputs the operations use under ``assets/``.

The manifest is TOML so a pack can be read, diffed and edited by hand::

    [pack]
    id = "dark-tomes"
    version = "1.0"
    game = "por"
    title = "Dark tomes"
    requires = []

    [[op]]
    kind = "text.add"
    key = "MIID_FLUX"
    text = "Flux"

    [[file]]
    path = "yme/EID_K_FLUX.cmp"      # disc path under files/; stored in the zip at files/<path>
    mode = "add"                     # add | replace
    sha1 = "..."                     # of the bytes in the zip
    base_sha1 = "..."                # replace only: the file it expects to replace

:func:`read_pack` checks the structure (keys, kinds, safe paths, hashes); what the operations mean is
:mod:`.ops`'s business.
"""

from __future__ import annotations

import hashlib
import io
import re
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Optional

MANIFEST = "manifest.toml"
EXTENSION = ".tcontent"
GAMES = ("por", "rd")
FILE_MODES = ("add", "replace")
PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class PackError(ValueError):
    pass


@dataclass(frozen=True)
class PackFile:
    path: str  # disc path under files/ ("yme/EID_K_FLUX.cmp")
    mode: str
    sha1: str
    base_sha1: Optional[str] = None


@dataclass
class Pack:
    id: str
    version: str
    game: str
    title: str = ""
    requires: list[str] = field(default_factory=list)
    ops: list[dict[str, Any]] = field(default_factory=list)
    files: list[PackFile] = field(default_factory=list)
    blobs: dict[str, bytes] = field(default_factory=dict, repr=False)  # zip member -> bytes (files/, assets/)

    def file_bytes(self, entry: PackFile) -> bytes:
        return self.blobs[f"files/{entry.path}"]

    def asset(self, path: str) -> bytes:
        member = _safe_member(path, "assets/")
        if member not in self.blobs:
            raise PackError(f"The pack has no {member}.")
        return self.blobs[member]


def sha1(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _safe_member(path: str, prefix: str = "") -> str:
    text = str(path).replace("\\", "/")
    pure = PurePosixPath(text)
    if not text or pure.is_absolute() or ".." in pure.parts or ":" in text or text.startswith("/"):
        raise PackError(f"Unsafe path in the pack: {path!r}")
    return text if text.startswith(prefix) else prefix + text


def parse_manifest(text: str) -> Pack:
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PackError(f"{MANIFEST} is not valid TOML: {exc}") from exc
    meta = doc.get("pack")
    if not isinstance(meta, dict):
        raise PackError(f"{MANIFEST} has no [pack] table.")
    pack_id = str(meta.get("id", ""))
    if not PACK_ID_RE.match(pack_id):
        raise PackError("The pack id is 1-64 lowercase letters, digits, '.', '_' or '-'.")
    game = meta.get("game")
    if game not in GAMES:
        raise PackError(f"The pack's game is one of {', '.join(GAMES)}, not {game!r}.")
    requires = meta.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(r, str) for r in requires):
        raise PackError("requires is a list of pack ids.")
    ops = doc.get("op", [])
    if not isinstance(ops, list) or not all(isinstance(op, dict) and isinstance(op.get("kind"), str) for op in ops):
        raise PackError("Every [[op]] needs a kind.")
    files = []
    for entry in doc.get("file", []):
        path = _safe_member(entry.get("path", ""))
        mode = entry.get("mode", "add")
        if mode not in FILE_MODES:
            raise PackError(f"{path}: mode is add or replace, not {mode!r}.")
        if mode == "replace" and not entry.get("base_sha1"):
            raise PackError(f"{path}: a replaced file needs the base_sha1 of the file it replaces.")
        files.append(PackFile(path, mode, str(entry.get("sha1", "")), entry.get("base_sha1")))
    if len({f.path.lower() for f in files}) != len(files):
        raise PackError("A file is listed twice.")
    return Pack(pack_id, str(meta.get("version", "")), game, str(meta.get("title", "")), list(requires),
                [dict(op) for op in ops], files)


def read_pack(source: Path | str | bytes) -> Pack:
    raw = source if isinstance(source, bytes) else Path(source).read_bytes()
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise PackError(f"Not a content pack (not a zip): {exc}") from exc
    with archive:
        names = archive.namelist()
        if MANIFEST not in names:
            raise PackError(f"The pack has no {MANIFEST}.")
        pack = parse_manifest(archive.read(MANIFEST).decode("utf-8"))
        for name in names:
            if name == MANIFEST or name.endswith("/"):
                continue
            member = _safe_member(name)
            if not member.startswith(("files/", "assets/")):
                raise PackError(f"Unexpected file in the pack: {name}")
            pack.blobs[member] = archive.read(name)
    for entry in pack.files:
        data = pack.blobs.get(f"files/{entry.path}")
        if data is None:
            raise PackError(f"files/{entry.path} is listed but missing.")
        if sha1(data) != entry.sha1:
            raise PackError(f"files/{entry.path} does not match its sha1.")
    return pack


def write_pack(target: Path | str | None, pack: Pack) -> bytes:
    """Write ``pack`` (its blobs included) as a zip; file hashes are filled in from the blobs. Returns the bytes."""
    files = []
    for entry in pack.files:
        data = pack.blobs.get(f"files/{entry.path}")
        if data is None:
            raise PackError(f"No bytes for files/{entry.path}.")
        files.append(PackFile(entry.path, entry.mode, sha1(data), entry.base_sha1))
    pack.files = files
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST, manifest_text(pack))
        for member in sorted(pack.blobs):
            archive.writestr(_safe_member(member), pack.blobs[member])
    raw = out.getvalue()
    if target is not None:
        Path(target).write_bytes(raw)
    return raw


def manifest_text(pack: Pack) -> str:
    lines = ["[pack]", f"id = {_value(pack.id)}", f"version = {_value(pack.version)}",
             f"game = {_value(pack.game)}", f"title = {_value(pack.title)}", f"requires = {_value(pack.requires)}"]
    for op in pack.ops:
        lines += ["", "[[op]]"] + [f"{_key(k)} = {_value(v)}" for k, v in op.items()]
    for entry in pack.files:
        lines += ["", "[[file]]", f"path = {_value(entry.path)}", f"mode = {_value(entry.mode)}",
                  f"sha1 = {_value(entry.sha1)}"]
        if entry.base_sha1:
            lines.append(f"base_sha1 = {_value(entry.base_sha1)}")
    return "\n".join(lines) + "\n"


_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(key: str) -> str:
    return key if _BARE_KEY.match(key) else _value(key)


def _value(value: Any) -> str:
    """A TOML value: strings, booleans, numbers, lists and inline tables (all a manifest needs)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
        escaped = "".join(c if ord(c) >= 0x20 else f"\\u{ord(c):04x}" for c in escaped)
        return f'"{escaped}"'
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_value(v)}" for k, v in value.items()) + " }" if value else "{}"
    raise PackError(f"Cannot write {type(value).__name__} values to a manifest.")
