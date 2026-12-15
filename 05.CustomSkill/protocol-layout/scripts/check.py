import json
from pathlib import Path
from decoder import compile_layout, decode, load, _unique

try:
    json.loads('{"page":[], "page":[]}', object_pairs_hook=_unique)
except ValueError:
    pass
else:
    raise AssertionError("duplicate key accepted")

root = Path(__file__).parent
vector = json.loads((root / "vector.json").read_text(encoding="utf-8"))
layout = load(root / "protocol.json")[vector["layout"]]
data = bytes.fromhex(vector["hex"])
assert layout[0] == len(data) == 49
for payload in (data, data + b"extra"):
    actual = decode(layout, payload)
    for field in actual:
        if type(field["value"]) is int and abs(field["value"]) >= 2**53:
            field["value"] = str(field["value"])
    assert json.dumps(actual, sort_keys=True) == json.dumps(vector["expected"], sort_keys=True)
for kind, raw, options in [
    ("bcd", "FA", {}), ("float", "0000", {}), ("double", "7FF0000000000000", {}),
    ("uint", "00", {"endian": "other"}), ("string", "00", {"encoding": "unknown"}),
    ("int", "00", {"scale": True}), ("bytes", "00", {"offset": 1}),
    ("uint", "00", {"options": {"scale": 2}}),
]:
    try:
        payload = bytes.fromhex(raw)
        decode(compile_layout([dict(path=["x"], type=kind, byte=len(payload), **options)]), payload)
    except ValueError:
        continue
    raise AssertionError(kind)
little = compile_layout([dict(path=["x"], type="int", byte=3, endian="little")])
assert decode(little, bytes.fromhex("9C FF FF"))[0]["value"] == -100
try:
    compile_layout([dict(path=["x"], type="bool", byte=0)])
except ValueError:
    pass
else:
    raise AssertionError("zero-width bool accepted")
uint32 = compile_layout([dict(path=["a", "b"], type="uint", byte=4)])
assert decode(uint32, bytes([255]*4))[0]["value"] == 4294967295
for field in [{}, {"class":"a","sub":"b"}, {"path":["a"],"sub":"b"},
              {"path":[" "]}, {"path":[],"type":"reserved"}]:
    try:
        compile_layout([{"type":"uint", "byte":1, **field}])
    except ValueError:
        continue
    raise AssertionError("invalid path accepted")
bit = dict(name="x", byteOffset=0, bitOffset=7)
for invalid in ([bit, dict(bit, name="y")], [dict(bit, bitLength=2)]):
    try:
        compile_layout([dict(path=["x"], type="uint", byte=1, bits=invalid)])
    except ValueError:
        continue
    raise AssertionError("invalid bits accepted")
try:
    decode(layout, data[:-1])
except ValueError:
    print("OK")
else:
    raise AssertionError("short payload accepted")
