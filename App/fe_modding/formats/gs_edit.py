"""Edits to a ``.gs`` model's triangles: drop the triangles skinned to some bones (a tiger's tail).

A chunk's display list is a run of ``0x98`` (GX triangle strip) commands: a u16 vertex count, then one record
per vertex: an optional matrix byte (chunk flag 2), position, normal, optional colour (attribute byte 0x10),
UV and optional second UV (attribute byte 0x80) indices, each a u16. :func:`drop_triangles` splits the strips
of the chunks it changes into triangles, keeps the ones the test lets through and writes each as a 3-vertex
strip (the first triangle of a strip has the strip's own winding, so odd triangles are written with their first
two vertices swapped). Chunks it doesn't change keep their bytes.

Which bone a vertex follows comes from :func:`formats.model.read_model_bytes` (composite chunks: the skinning
buffer's weights), whose chunks are those of the model's first chunk list.
"""

from __future__ import annotations

import struct
from typing import Callable, Sequence

from . import gs_file
from . import model as gs_model

STRIP = 0x98


def record_size(chunk: gs_file.GsChunk) -> int:
    attributes = (chunk.attr_mask >> 8) & 0xFF
    return (1 if chunk.flags & 2 else 0) + 6 + (2 if attributes & 0x10 else 0) + (2 if attributes & 0x80 else 0)


def raw_strips(chunk: gs_file.GsChunk) -> list[list[bytes]]:
    """The chunk's strips as raw vertex records."""
    data, size, at, out = chunk.display_list, record_size(chunk), 0, []
    while at + 3 <= len(data) and data[at] == STRIP:
        (count,) = struct.unpack_from(">H", data, at + 1)
        at += 3
        out.append([data[at + i * size: at + (i + 1) * size] for i in range(count)])
        at += count * size
    return out


def encode_strips(strips: Sequence[Sequence[bytes]]) -> bytes:
    out = bytearray()
    for strip in strips:
        out += struct.pack(">BH", STRIP, len(strip)) + b"".join(strip)
    out += bytes(-len(out) % 32)
    return bytes(out)


def triangles(strip: Sequence) -> list[tuple]:
    """The strip's triangles, each in the strip's winding (odd ones with the first two vertices swapped)."""
    return [(strip[i + 1], strip[i], strip[i + 2]) if i % 2 else (strip[i], strip[i + 1], strip[i + 2])
            for i in range(len(strip) - 2)]


def drop_triangles(data: bytes, drop: Callable[[int, Sequence[gs_model.StripVertex]], bool]) -> tuple[bytes, dict]:
    """``data`` (a ``.gs``) without the triangles ``drop(chunk_index, vertices)`` is true for; also returns
    ``{chunk index: triangles dropped}``. Chunk indices count the first chunk list's chunks."""
    gs = gs_file.read_gs(data)
    decoded = gs_model.read_model_bytes(data).chunks
    chunks = next((lst for lst in gs.chunk_lists if lst), [])
    if len(chunks) != len(decoded):
        raise ValueError("The model's chunk lists do not match its decoded chunks.")
    dropped = {}
    for index, (chunk, model_chunk) in enumerate(zip(chunks, decoded)):
        raw = raw_strips(chunk)
        if [len(s) for s in raw] != [len(s) for s in model_chunk.strips]:
            raise ValueError(f"Chunk {index}: its strips do not decode the same way twice.")
        kept, gone = [], 0
        for raw_strip, strip in zip(raw, model_chunk.strips):
            for raw_tri, tri in zip(triangles(raw_strip), triangles(strip)):
                if drop(index, tri):
                    gone += 1
                else:
                    kept.append(list(raw_tri))
        if gone:
            chunk.display_list = encode_strips(kept)
            dropped[index] = gone
    return (gs_file.write_gs(gs) if dropped else data), dropped


def follows(vertex: gs_model.StripVertex, bones: set[int], share: float = 0.5) -> bool:
    """The vertex's weight on ``bones`` is over ``share``."""
    return sum(w for b, w in zip(vertex.bone_indices, vertex.bone_weights) if b in bones) > share
