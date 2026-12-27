"""CPU replay of synchronized and deliberately relaxed two-CTA tile reads."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from semu.tests.nvcc_matrix import paired_tiles  # noqa: E402
from semu.tools.triton_replay import replay  # noqa: E402


def check(reports, kernel, relaxed):
    # Rank 0 issues the instruction and reads both ranks. The local tile
    # is ordered by __syncthreads(). Only the remote tile needs the release.
    mnemonic, size = {"pair_copy": ("UTCCP", 4096),
                      "pair_mma": ("UTCHMMA", 4096 + 256)}[kernel]
    covered = set()
    for event in reports:
        if (event["a_insn"] != "STS" or event["b_insn"] != mnemonic or
                not event["key"].endswith(":shared:cta1") or ":c0:" not in event["key"]):
            raise AssertionError(f"unexpected conflict in {kernel}: {event}")
        covered.update(range(*event["overlap"]))
    expected = size if relaxed else 0
    if len(covered) != expected:
        raise AssertionError(f"{kernel} relaxed={relaxed} reported {len(covered)}/{expected} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--nvcc", default="nvcc")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="semu-peer-order-") as tmp:
        binary = Path(tmp) / "pair.cubin"
        for relaxed in (False, True):
            flags = ["-DSEMU_RELAXED_PEER_INPUTS"] if relaxed else []
            subprocess.run([args.nvcc, "--cubin", "-std=c++20", "-O3", "-arch=sm_100a",
                            *flags, Path(__file__).with_name("tcgen05_pair.cu"),
                            "-o", binary], check=True)
            for probe in paired_tiles():
                directory = Path(tmp) / f"{probe.symbol}-{relaxed}"
                probe.save(directory, binary.read_bytes(), 100)
                for mode in ("precise", "mechanism"):
                    extra = ["--race", "--instruction-limit=150000"]
                    if mode == "mechanism":
                        extra.append("--hazards=trap")
                    report = replay(args.cli, directory, mode, extra=extra)
                    check(report["races"], probe.symbol, relaxed)
    print("8/8 two-CTA transfer and multiplication ordering checks passed")


if __name__ == "__main__":
    main()
