"""Expanded sm120 variant catalog v2: generation, schema, refs and native words."""

import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.check_variant_catalog_v2 import (
    Entropy,
    CheckFailure,
    check_corpus,
    check_native,
    check_author_vectors,
    bind_native_sass,
    encode_v2,
    select_v2_simple,
    read_isa,
    read_json,
    schema_errors,
)
from assembler import parse_sass
from tools.variant_catalog_v2 import GENERATED, apply_author_patch, generate_all

SCHEMA = ROOT / "assembler" / "schema" / "variant-catalog-v2.schema.json"


def digest(paths):
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }


outputs = [
    GENERATED / "profile.json",
    GENERATED / "catalog.json",
    GENERATED / "scope.json",
    GENERATED / "coverage.md",
]
before = digest(outputs)
generate_all()
after = digest(outputs)
assert after == before, "v2 generation is not deterministic"

schema = read_json(SCHEMA)
profile = read_json(GENERATED / "profile.json")
catalog = read_json(GENERATED / "catalog.json")
db = read_isa()

validator = Entropy(db, profile, catalog, schema)
validator.check_all()
assert len(catalog["variants"]) == 1414

native = check_native(profile, catalog, db)
assert native["instructions"] == 7
assert set(native["classes"]) == {
    "ffma__RRR_RRR",
    "ffma__RIR_RIR",
    "ldg_memdesc__Ra64",
    "bra__CONV_DIV",
    "bssy_reliability_",
    "bsync_reliability_",
    "depbar__LE",
}
authored = check_author_vectors(profile, catalog, db)
assert authored["vectors"] >= 2
assert authored["files"] >= 1

# GAPv1 G1: a runtime predicate mask cannot shrink the write set to bits 0..2.
r2p_runtime = bind_native_sass(
    "R2P PR,R0,R2;[7:7:{}:5:1]", profile, catalog, db
)
r2p_write = next(e for e in r2p_runtime["effects"] if e["id"] == "implicit.predicate_write")
assert [r["index"] for r in r2p_write["resources"]] == list(range(7))
assert r2p_write["coverage"] == "partial"
r2p_imm = bind_native_sass(
    "R2P PR,R0,0x5;[7:7:{}:5:1]", profile, catalog, db
)
r2p_imm_write = next(e for e in r2p_imm["effects"] if e["id"] == "implicit.predicate_write")
assert [r["index"] for r in r2p_imm_write["resources"]] == [0, 2]
ur2up_runtime = bind_native_sass(
    "UR2UP UPR,UR6,UR8;[7:7:{}:5:1]", profile, catalog, db
)
ur2up_runtime_write = next(
    e for e in ur2up_runtime["effects"] if e["id"] == "implicit.predicate_write"
)
assert [r["index"] for r in ur2up_runtime_write["resources"]] == list(range(7))
ur2up_imm = bind_native_sass(
    "UR2UP UPR,UR6,0x5;[7:7:{}:5:1]", profile, catalog, db
)
ur2up_imm_write = next(
    e for e in ur2up_imm["effects"] if e["id"] == "implicit.predicate_write"
)
assert [r["index"] for r in ur2up_imm_write["resources"]] == [0, 2]

# GAPv1 G2: predicated indirect flow keeps a fallthrough; unconditional does not.
brxu_cond = bind_native_sass(
    "@P0 BRXU {UR6,UR7},0x0;[7:7:{}:5:1]", profile, catalog, db
)
assert [edge["kind"] for edge in brxu_cond["flow"]] == ["indirect", "next"]
brxu_uncond = bind_native_sass(
    "BRXU {UR6,UR7},0x0;[7:7:{}:5:1]", profile, catalog, db
)
assert [edge["kind"] for edge in brxu_uncond["flow"]] == ["indirect"]

# GAPv1 G3a/G3c: access width comes from the size modifier, not destination width.
for suffix, width in (("U8", 1), ("U16", 2), ("", 4)):
    opcode = "LDG.E" + (f".{suffix}" if suffix else "")
    bound = bind_native_sass(
        f"{opcode} R0,desc[{{UR4,UR5}}][{{R2,R3}}];[2:7:{{}}:4:0]",
        profile, catalog, db,
    )
    assert bound["memory"][0]["bytes"] == width
ldl = bind_native_sass("LDL R7,[R2];[1:7:{}:5:0]", profile, catalog, db)
assert ldl["memory"][0]["action"] == "load"
assert ldl["memory"][0]["space"] == "local"
stl = bind_native_sass("STL [R2],R7;[7:0:{}:5:0]", profile, catalog, db)
assert stl["memory"][0]["action"] == "store"
assert stl["memory"][0]["space"] == "local"

# GAPv1 G3b: strong/weak memory order and GPU scope are independently visible.
stg_strong = bind_native_sass(
    "STG.E.STRONG.GPU desc[{UR4,UR5}][{R2,R3}],R1;[7:0:{}:5:0]",
    profile, catalog, db,
)
assert (stg_strong["memory"][0]["order"], stg_strong["memory"][0]["scope"]) == (2, 4)
stg_weak = bind_native_sass(
    "STG.E desc[{UR4,UR5}][{R2,R3}],R1;[7:0:{}:5:0]",
    profile, catalog, db,
)
assert (stg_weak["memory"][0]["order"], stg_weak["memory"][0]["scope"]) == (1, 0)

# GAPv1 G4: MIN_WAIT_NEEDED is materialized; zero/one normalize to one.
issue_values = {record["timing"]["issue_min"] for record in catalog["variants"].values()}
assert issue_values == {1, 2, 4, 5, 6, 8, 11}
assert catalog["variants"]["bar__ARV_II_II"]["timing"]["issue_min"] == 6

# GAPv1 validation: select FFMA RIR from v2 syntax without class/opcode choice.
ffma_inst, = parse_sass("FFMA R5,R5,0f3fa00000,R4;[7:7:{}:5:1]")
selected = select_v2_simple(ffma_inst, catalog, profile, db)
assert selected is not None
selected_record, selected_slots, selected_raw = selected
assert selected_record["id"] == "ffma__RIR_RIR"
assert selected_slots["Sb"] == 0x3FA00000
assert encode_v2(selected_record, selected_raw, selected_slots, profile, db) == (
    0x3FA0000005057823,
    0x000FCA0000000004,
)

# GAPv1 validation: concrete full/partial writes and implicit RPC/CGAB resources.
ffma_plain = bind_native_sass(
    "FFMA R5,R5,R4,R0;[7:7:{}:5:1]", profile, catalog, db
)
ffma_guarded = bind_native_sass(
    "@P0 FFMA R5,R5,R4,R0;[7:7:{}:5:1]", profile, catalog, db
)
assert next(e for e in ffma_plain["effects"] if e["id"] == "dst")["coverage"] == "full"
assert next(e for e in ffma_guarded["effects"] if e["id"] == "dst")["coverage"] == "partial"
rpc = bind_native_sass(
    "RPCMOV.32 Rpc.LO,R1;[7:7:{}:5:1]", profile, catalog, db
)
assert next(e for e in rpc["effects"] if e["id"].startswith("implicit.rpc_"))[
    "resources"
] == [{"file": "RPC", "index": 0}]
cgab = bind_native_sass(
    "UCGABARSET UR1;[7:7:{}:5:1]", profile, catalog, db
)
assert next(e for e in cgab["effects"] if e["id"] == "implicit.cgabarrier_write")[
    "resources"
] == [{"file": "CGABARRIER", "index": 0}]


def rejects(mutator, check):
    bad = copy.deepcopy(catalog)
    mutator(bad)
    subject = Entropy(db, profile, bad, schema)
    try:
        check(subject)
    except (CheckFailure, ValueError, KeyError, IndexError):
        return
    assert subject.problems, "representative malformed record was accepted"


rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"].__setitem__("id", "bad id"),
    lambda subject: subject.check_schema(),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["controls"]["claims"][
        "dst_wr_sb"
    ].__setitem__("fixed", 0),
    lambda subject: subject.check_control_domains(),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["effects"][0].__setitem__(
        "guard", "missing.guard"
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)

bad_condition = copy.deepcopy(catalog)
bad_condition["variants"]["ffma__RIR_RIR"]["encoding"]["checks"][0][
    "require"
] = False
try:
    bind_native_sass(
        "FFMA R5,R5,0f3fa00000,R4;[7:7:{}:5:1]",
        profile,
        bad_condition,
        db,
    )
except (CheckFailure, ValueError):
    pass
else:
    raise AssertionError("false v2 encoding condition was accepted")
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["controls"]["domain"].pop(),
    lambda subject: subject.check_control_domains(),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["controls"]["domain"][0].__setitem__(
        "stall", [[0, 1]]
    ),
    lambda subject: subject.check_control_domains(),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["events"][0]["effects"].append(
        "missing.effect"
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["encoding"]["fields"][0].__setitem__(
        "to", [[127, 127]]
    ),
    lambda subject: subject.check_encoding_slices(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["effects"][1].__setitem__(
        "id", value["variants"]["ffma__RIR_RIR"]["effects"][0]["id"]
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["effects"][1].__setitem__(
        "connectors", ["Ra_URb"]
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["effects"][1].__setitem__(
        "coverage", "full"
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["timing"].__setitem__(
        "operation", "latency.missing"
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)
rejects(
    lambda value: value["variants"]["ffma__RIR_RIR"]["events"][0]["args"].__setitem__(
        "mask", {"symbol": "missing.mask"}
    ),
    lambda subject: subject.check_refs(subject.catalog["variants"]["ffma__RIR_RIR"]),
)

record = copy.deepcopy(catalog["variants"]["ffma__RIR_RIR"])
try:
    apply_author_patch(
        record,
        {"upsert": {"flow": [{"kind": "next", "when": True, "guard": "unconditional"}]}},
    )
except ValueError:
    pass
else:
    raise AssertionError("positional/unknown author array patch was accepted")

# Composite selection must work with legacy class dispatch disabled.
from unittest.mock import patch
from assembler.sass_matcher import SassMatcher
from tools.cubin_reader import parse_eiattr
import struct

with patch.object(SassMatcher, "_try_match", side_effect=AssertionError("legacy dispatch")):
    load = bind_native_sass("LDG.E R0,desc[{UR4,UR5}][{R2,R3}+0x8];[2:7:{1}:4:0]",
                            profile, catalog, db)
assert load["class"] == "ldg_memdesc__Ra64"
assert catalog["variants"]["hadd2_F32i_"]["encoding"]["zero_width_slots"] == ["Sb"]
assert parse_eiattr(bytes.fromhex("013e0000024c1000031b8000041c040010000000")) == [
    (0x3e, b""), (0x4c, bytes([16])), (0x1b, bytes([128, 0])), (0x1c, struct.pack("<I", 16))]

mov = "MOV R[UR5], R16;[7:7:{}:5:1]"
indexed = bind_native_sass(mov, profile, catalog, db, {"dynamic_register_range": {"URd": [4, 7]}})
by_id = {e["id"]: e for e in indexed["effects"]}
assert by_id["read.URd"]["resources"] == [{"file": "UGPR", "index": 5}]
assert by_id["write.indexURd"]["resources"] == [{"file": "GPR", "index": i} for i in range(4, 8)]
assert not indexed["missing_effect_inputs"]
assert bind_native_sass(mov, profile, catalog, db)["missing_effect_inputs"] == ["dynamic_register_range"]
for bounds in ([2, 1], [254, 255], [False, 2]):
    try:
        bind_native_sass(mov, profile, catalog, db, {"dynamic_register_range": {"URd": bounds}})
    except CheckFailure:
        pass
    else:
        raise AssertionError(f"invalid indexed range accepted: {bounds}")

tma = bind_native_sass("UTMALDG.2D [UR8], [UR16];[7:3:{}:12:1]", profile, catalog, db,
                       {"tma_object": "map0", "memory_alias": "A", "memory_bytes": 128})
assert not tma["missing_effect_inputs"]
assert [tma["memory"][0][k] for k in ("tma_object", "memory_alias", "bytes")] == ["map0", "A", 128]

tensor = bind_native_sass(
    "HMMA.16816.F32.BF16 R[UR4], {R16,R17,R18,R19}, {R20,R21}, R[UR4], UPT;[7:7:{}:1:0]",
    profile, catalog, db, {"dynamic_register_range": {"URd": [40, 40], "URc": [40, 40]}})
for effect in tensor["effects"]:
    if effect["id"] in ("write.indexURd", "read.indexURc"):
        assert [r["index"] for r in effect["resources"]] == list(range(40, 44))

nop = bind_native_sass("NOP;[7:7:{}:1:0]", profile, catalog, db,
                       {"mbarrier_source": {"pending_count_ur": 7}})
assert nop["metadata"][0]["args"]["flags"] == 0x107
assert nop["metadata"][0]["args"]["address"] == 7
vote = "VOTE.ANY R0,PT,PT;[7:7:{}:1:0]"
for value in (True, False):
    vote_bound = bind_native_sass(vote, profile, catalog, db, {"warp_wide_site": value})
    assert not vote_bound["missing_metadata_inputs"]
    assert any(f["kind"] == "elf.warp_wide_site" for f in vote_bound["metadata"]) == value

if shutil.which("cuobjdump") or Path("/usr/local/cuda/bin/cuobjdump").exists():
    corpus = check_corpus(
        profile,
        catalog,
        db,
        sorted((ROOT / "tests").rglob("*.cubin")),
        max_failures=10,
    )
    assert not corpus.failures, corpus.failures
    assert corpus.encoded == corpus.instructions
    assert corpus.effects_checked == corpus.instructions
    assert corpus.metadata_functions == corpus.functions
    assert corpus.elf_register_functions == corpus.elf_metadata_functions == corpus.functions
    assert corpus.cubins >= 9
    assert corpus.functions >= 20

print(
    "variant catalog v2: 1414 records, exact controls/native words, "
    f"{corpus.cubins if 'corpus' in locals() else 0} native sm120 cubins passed"
)
