"""Read CUDA text sections without loading libraries or launching kernels."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile

from sassdbg.lift import _elf_sections

TARGETS = ("sm90", "sm100", "sm120")


def _target(header):
    if len(header) < 52 or header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\xbe\0":
        return None
    # In EM_CUDA images the physical SM moved by one byte with ABI v8.
    if header[7:9] == b"\x33\x07":
        sm = header[48]
    elif header[7:9] == b"\x41\x08":
        sm = header[49]
    else:
        raise ValueError("unrecognized CUDA ELF ABI")
    target = f"sm{sm}"
    if target not in TARGETS:
        raise ValueError(f"unsupported target {target}")
    return target


def cubin_files(path, cuobjdump, batch_size, targets=TARGETS):
    """Yield (target, path). Extracted files only live until the next batch."""
    if batch_size <= 0:
        raise ValueError("batch size must be positive")
    path = Path(path).resolve()
    with path.open("rb") as src:
        target = _target(src.read(64))
        if target:
            if target in targets:
                yield target, path
            return
    if path.suffix == ".cubin":
        raise ValueError(f"{path} is not a CUDA ELF64 image")

    listing = subprocess.check_output([cuobjdump, "--list-elf", path], text=True)
    pattern = re.compile(r"ELF file\s+\d+: ([\w.-]+\.sm_(90|100|120)[af]?\.cubin)")
    names = [(match[1], "sm" + match[2]) for line in listing.splitlines()
             if (match := pattern.fullmatch(line.strip())) and "sm" + match[2] in targets]
    if not names:
        print(f"Skipping {path} with no matching ELF images", file=sys.stderr)
        return
    # CUDA libraries can contain thousands of large images. Keep only one
    # extraction batch on disk, and one image in memory at a time.
    for start in range(0, len(names), batch_size):
        group = names[start:start + batch_size]
        with tempfile.TemporaryDirectory(prefix="semu-cubin-") as tmp:
            wanted = ",".join(name for name, _ in group)
            subprocess.run([cuobjdump, "--extract-elf", wanted, path], cwd=tmp,
                           check=True, stdout=subprocess.DEVNULL)
            for name, arch in group:
                yield arch, Path(tmp) / name


def cubin_images(path, cuobjdump, batch_size):
    """Yield (target, image name, sections) from a standalone cubin or host DSO."""
    for arch, file in cubin_files(path, cuobjdump, batch_size):
        yield arch, file.name, _elf_sections(file.read_bytes())


def text_sections(sections):
    for name, text in sections.items():
        if (name == ".text" or name.startswith(".text.")) and text:
            if len(text) % 16:
                raise ValueError(f"partial SASS instruction in section {name}")
            yield name, text
