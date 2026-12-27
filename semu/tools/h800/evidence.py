"""Turn local packs and completed trainctl output into a CPU-only SM90 archive."""
import argparse
import base64
import json
import lzma
from pathlib import Path
import re
import zlib

from sassdbg.lift import _elf_sections
from semu.tools.h800 import build, worker
from semu.tools.h800.worker import digest

CAPTURE = build.ROOT / "notes/sm90/data/h800/controls.json.xz"
DEVICE_FIELDS = ("name", "cc", "sm_count", "optin_shared", "driver", "ecc")


def scrub_debug_line(code):
    """Replace host directories only inside DWARF, leaving all offsets intact."""
    sections = _elf_sections(code)
    line = sections.get(".debug_line", b"")
    if b"/home/" not in line:
        return code
    clean = re.sub(rb"/home/[ -~]+", lambda m: b"_" * len(m[0]), line)
    if code.count(line) != 1:
        raise ValueError("ambiguous debug section")
    result = code.replace(line, clean)
    if _elf_sections(result) != {**sections, ".debug_line": clean}:
        raise ValueError("changed a section outside .debug_line")
    return result


def read_result(root, result):
    """Associate a successful response with its exact source and ordered inputs."""
    manifest = json.loads((root / "manifest.json").read_bytes())
    if (result["state"] != "succeeded" or result["returncode"] != 0 or result["stderr"]
            or result["truncated"] != {"stdout": False, "stderr": False}):
        raise ValueError("failed or incomplete diagnostic")
    header, *rows = map(json.loads, result["stdout"].splitlines())
    device = header["device"]
    if device["cc"] != [9, 0] or device["device"] != manifest["device"]:
        raise ValueError("unexpected device")
    part, = [p for p in manifest["parts"] if p["batch"] == header["batch"]]
    if (part["source"] != result["source"]["sha256"] or
            part["source"] != digest((root / part["script"]).read_bytes())):
        raise ValueError("source digest mismatch")
    if header["count"] != len(rows) or part["ids"] != [row["id"] for row in rows]:
        raise ValueError("missing, reordered or unexpected results")

    cases, blobs = [], {}
    for name in part["ids"]:
        path = root / name
        case = manifest["cases"][name]
        code, before = (path / "kernel.cubin").read_bytes(), (path / "initial.bin").read_bytes()
        if case["id"] != name or digest((path / "expected.bin").read_bytes()) != case["reference"]:
            raise ValueError(f"{name}: local reference changed")
        worker.validate_launch(case, code, before)
        blobs[case["initial"]] = before
        blobs[case["code"]] = code
        cases.append(case)
    if digest(build.payload(cases, blobs)) != part["batch"]:
        raise ValueError("local batch does not match device batch")

    batch = dict(job=result["id"], revision=manifest["revision"], batch=part["batch"],
                 source=part["source"], ids=part["ids"],
                 device={k: device[k] for k in DEVICE_FIELDS})
    stored = {}
    for case, row in zip(cases, rows, strict=True):
        # Preserve the original digest separately from the sanitized CPU cubin.
        code = scrub_debug_line(blobs[case["code"]])
        if b"/home/" in code:
            raise ValueError("unredacted home directory")
        before = blobs[case["initial"]]
        stored[case["initial"]] = before
        stored[digest(code)] = code
        case.update(replay=digest(code), image=row["image"], raw="data" in row)
        if case["raw"]:
            data = zlib.decompress(base64.b64decode(row["data"], validate=True))
            worker.check_guards(case, before, data)
            if digest(data) != row["image"]:
                raise ValueError("raw readback digest mismatch")
            stored[row["image"]] = data
        elif case["image"] != case["reference"]:
            raise ValueError(f"{case['id']}: difference without a complete readback")
    return batch, cases, stored


def collect(pairs, path):
    batches, records, blobs = [], {}, {}
    for directory, filename in pairs:
        batch, cases, data = read_result(directory, json.loads(filename.read_bytes()))
        for case in cases:
            if case["id"] in records:
                raise ValueError("duplicate result " + case["id"])
            records[case["id"]] = case
        batches.append(batch)
        blobs.update(data)
    archive = dict(version=1, batches=batches, cases=records,
                   blobs={key: base64.b64encode(value).decode() for key, value in blobs.items()})
    with path.open("xb") as output:
        output.write(lzma.compress(build.encode(archive)))
    print(f"{len(batches)} batches, {len(records)} cases, {len(blobs)} unique blobs")


def load(path=CAPTURE):
    archive = json.loads(lzma.decompress(path.read_bytes()))
    records = archive["cases"]
    names = [name for part in archive["batches"] for name in part["ids"]]
    if archive["version"] != 1 or sorted(names) != sorted(records) or not names:
        raise ValueError("inconsistent capture index")
    blobs = {}
    for key, blob in archive["blobs"].items():
        data = base64.b64decode(blob, validate=True)
        if digest(data) != key:
            raise ValueError("corrupt evidence")
        blobs[key] = data
    for name, case in records.items():
        if name != case["id"]:
            raise ValueError("case identifier changed")
        before = blobs[case["initial"]]
        worker.validate_launch(dict(case, code=case["replay"]), blobs[case["replay"]], before)
        if case["raw"]:
            worker.check_guards(case, before, blobs[case["image"]])
        elif case["image"] != case["reference"]:
            raise ValueError("unexplained result")
    return archive["batches"], records, blobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, nargs=2, action="append", required=True,
                        metavar=("PACK", "RESULT.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    collect(args.result, args.out)


if __name__ == "__main__":
    main()
