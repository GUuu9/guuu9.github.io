"""JSON payload layout reference implementation (Python 3)."""
import json
import math
import struct


def name(value):
    return isinstance(value, str) and bool(value.strip())


def compile_layout(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("empty or invalid layout")
    fields = []
    cursor = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"field {i}")
        kind, size = row.get("type"), row.get("byte")
        path = row.get("path")
        if "class" in row or "sub" in row:
            raise ValueError(f"use path at {i}")
        if kind != "reserved" or "path" in row:
            if not isinstance(path, list) or not path or not all(map(name, path)):
                raise ValueError(f"path at {i}")
        if (kind not in ("int", "uint", "float", "double", "bcd", "bool", "string", "bytes", "reserved")
                or type(size) is not int or size < 1
                or (kind == "float" and size != 4)
                or (kind == "double" and size != 8)
                or (kind == "bool" and size > 1)
                or (kind in ("int", "uint") and size > 8)):
            raise ValueError(f"type or width at {i}")
        if "options" in row:
            raise ValueError(f"nested options unsupported at {i}")
        offset = cursor
        cursor += size
        if kind == "reserved":
            continue
        numeric = kind in ("uint", "int", "float", "double")
        endian = row.get("endian", "big")
        if endian not in ("big", "little") or ("endian" in row and not numeric):
            raise ValueError(f"endian at {i}")
        codec = row.get("encoding")
        if "encoding" in row and (kind != "string" or not name(codec)
                                  or codec.lower() not in ("utf-8", "ascii", "cp949")):
            raise ValueError(f"encoding at {i}")
        for option in ("scale", "offset"):
            if option in row:
                x = row[option]
                if not numeric or not (type(x) is int or type(x) is float and math.isfinite(x)):
                    raise ValueError(f"{option} at {i}")
        bits, used = {}, {}
        if "bits" in row:
            specs = row["bits"]
            if kind not in ("bytes", "uint") or not isinstance(specs, list) or not specs:
                raise ValueError(f"bits at {i}")
            for spec in specs:
                if not isinstance(spec, dict):
                    raise ValueError(f"bit at {i}")
                key = spec.get("name")
                b, s, n = spec.get("byteOffset"), spec.get("bitOffset"), spec.get("bitLength", 1)
                if (not name(key) or key in bits or any(type(x) is not int for x in (b, s, n))
                        or not 0 <= b < size or s < 0 or n < 1 or s + n > 8):
                    raise ValueError(f"bit range or name at {i}")
                mask = (1 << n) - 1
                if used.get(b, 0) & (mask << s):
                    raise ValueError(f"overlapping bits at {i}")
                used[b] = used.get(b, 0) | (mask << s)
                bits[key] = (b, s, mask)
        fields.append((path, kind, size, offset, bits, row.copy()))
    return cursor, fields


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def load(filename):
    with open(filename, encoding="utf-8") as source:
        data = json.load(source, object_pairs_hook=_unique)
    if not isinstance(data, dict) or not data or not all(map(name, data)):
        raise ValueError("invalid layout names")
    return {key: compile_layout(rows) for key, rows in data.items()}


def decode(layout, payload, encoding="utf-8"):
    length, fields = layout
    if not isinstance(payload, bytes) or len(payload) < length:
        raise ValueError(f"expected at least {length} bytes")
    result = []
    for path, kind, size, offset, bits, row in fields:
        raw = payload[offset:offset + size]
        value = _read(kind, raw, row, encoding, offset)
        flags = {}
        for key, (b, shift, mask) in bits.items():
            part = (raw[b] >> shift) & mask
            flags[key] = bool(part) if mask == 1 else part
        item = dict(path=path.copy(), type=kind, value=value, bits=flags)
        if "scale" in row or "offset" in row:
            item["raw"] = value
            item["value"] = value * row.get("scale", 1) + row.get("offset", 0)
            if isinstance(item["value"], float) and not math.isfinite(item["value"]):
                raise ValueError(f"non-finite result at byte {offset}")
        result.append(item)
    return result


def _read(kind, raw, row, encoding, offset):
    size = len(raw)
    endian = row.get("endian", "big")
    if kind in ("int", "uint"):
        value = int.from_bytes(raw, endian, signed=kind == "int")
    elif kind in ("float", "double"):
        fmt = (">" if endian == "big" else "<") + ("f" if size == 4 else "d")
        value = struct.unpack(fmt, raw)[0]
        if not math.isfinite(value):
            raise ValueError(f"non-finite number at byte {offset}")
    elif kind == "bcd":
        value = raw.hex()
        if not value.isdigit():
            raise ValueError(f"invalid BCD at byte {offset}")
    elif kind == "bool":
        value = bool(raw[0])
    elif kind == "string":
        value = raw.split(b"\0", 1)[0].decode(row.get("encoding", encoding))
    else:
        value = list(raw)
    return value
