"""Change burst order while keeping the two roles and the pressure prefix fixed."""

from subcores import measure as measure, writer, HERE
import subcores
import sys


def build(arch):
    sys.path.insert(0, str(HERE.parent.parent))
    from assembler import assemble
    from predicates import sources

    src = sources(arch)
    cases = {
        (0, k): assemble(src[k], arch=arch, strict_deps=True) for k in ("reset", "read")
    }
    for shift in (-16, -4, -1, 0, 1, 4, 16):
        for i in range(5):
            for j in range(5):
                s = writer(src["read"], "D", i, j, 44, shift)
                cases[0, ("D", i, j, shift)] = assemble(s, arch=arch, strict_deps=True)
    return cases


def save(arch, results):
    subcores.save(arch, results, "shifts", "shift")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent.parent / "assembler"))
    save("sm120", measure(build("sm120")))
