"""Exercise the streaming probe and standalone-cubin scanner on CPU."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PROBE = Path(sys.argv[1]).resolve()
CUBIN = ROOT / "tests/m2_smoke.cubin"


def count(arch, data):
    result = subprocess.run([PROBE, "count-variants", f"--arch={arch}"],
                            input=data, capture_output=True)
    if len(data) % 16:
        assert result.returncode == 2 and b"truncated" in result.stderr and not result.stdout
        return
    result.check_returncode()
    report = json.loads(result.stdout)
    assert report["arch"] == arch and report["slots"] == len(data) // 16
    return report["rows"]


def scan(*paths, status=0):
    args = [sys.executable, ROOT / "semu/tools/audit_compute.py", "--strict", "--json",
            "--probe", PROBE, "--cuobjdump", "unused-for-standalone-cubins", *paths]
    result = subprocess.run(args, capture_output=True, text=True)
    assert result.returncode == status, result.stderr
    return json.loads(result.stdout)


def main():
    assert count("sm100", b"") == []
    count("sm90", bytes(65537))
    for arch, op, lo, hi in (
        ("sm90", "HGMMA", 0x79f0, 0x000fe20008700000),
        ("sm100", "LDTM", 0x000000ff000079ee, 0x000fe20008040000),
        ("sm120", "NOP", 0x7918, 0x000fc00000000000),
    ):
        word = struct.pack("<QQ", lo, hi)
        data = bytes(16) + word * 4097 + struct.pack("<QQ", 0x10007f55, 0x000fe00000000000)
        rows = {r["kind"]: r for r in count(arch, data)}
        assert rows["zero"]["count"] == rows["illegal"]["count"] == 1
        row = rows["decoded"]
        assert row["first"] == 1 and row["count"] == 4097
        assert row["mnemonic"] == op and row["handler"] and row["state"] == "functional"
        assert int(row["lo"], 0) == lo and int(row["hi"], 0) == hi

    original, = scan(CUBIN)
    assert original["images"] == original["sections"] == 1
    assert original["counts"]["functional"] == original["slots"] == 24
    first = next(r for r in original["rows"] if not r["first"])
    old = struct.pack("<QQ", int(first["lo"], 0), int(first["hi"], 0))
    with tempfile.TemporaryDirectory() as tmp:
        # Insert a graphics-only encoding into a private copy, without
        # executing it. Verify absolute stream index vs section-relative PC.
        modified = Path(tmp) / "graphics.cubin"
        modified.write_bytes(CUBIN.read_bytes().replace(
            old, struct.pack("<QQ", 0x7920, 0x000fe20000000000), 1))
        combined, = scan(CUBIN, modified, status=1)
        assert combined["counts"]["no_handler"] == combined["counts"]["decode-only"] == 1
        row = next(r for r in combined["rows"] if not r["handler"])
        assert row["mnemonic"] == "AL2P" and row["first"] == 24
        assert row["image"] == modified.name and row["section"] == ".text.k" and not row["pc"]


if __name__ == "__main__":
    main()
