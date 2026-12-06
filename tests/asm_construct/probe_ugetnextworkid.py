"""Hand-scheduled UGETNEXTWORKID control and query_cancel probe."""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from assembler import CudaModule, assemble_flat
from sassdbg.cubin import load_kernel
from sassdbg.lift import dump_cubin


SOURCE = ROOT / 'tests/ugetnextworkid_probe.cu'
SYMBOL = 'ugetnextworkid_probe'
NVCC = Path('/usr/local/cuda-13.4/bin/nvcc')
CUOBJDUMP = Path('/usr/local/cuda-13.4/bin/cuobjdump')
UNLAUNCHED = 0x7fffffff


def extract_cubin(executable, work):
    subprocess.run([CUOBJDUMP, '-xelf', 'all', executable], cwd=work, check=True,
                   stdout=subprocess.DEVNULL)
    for path in sorted(work.glob('*.sm_120a.cubin')):
        funcs = [f for f in dump_cubin(str(path)) if f.name == SYMBOL]
        if funcs:
            return path, funcs[0]
    raise RuntimeError('UGETNEXTWORKID cubin not found')


def replace_words(image, section, words):
    text = b''.join(struct.pack('<QQ', *word) for word in words)
    return image[:section.file_off] + text + image[section.file_off + len(text):]


def run(image, grid=1):
    mod = CudaModule(image)
    out = mod.devmem_alloc(16 * grid)
    status = mod.devmem_alloc(20 * grid)
    try:
        mod.device_write(out, bytes(16 * grid))
        mod.device_write(
            status,
            struct.pack(f'<{5 * grid}i', *([UNLAUNCHED, -1, -1, -1, -1] * grid)))
        mod.launch(SYMBOL, grid=(grid,), block=(32,), args=[out, status])
        mod.synchronize()
        handles = list(struct.iter_unpack('<4I', mod.device_read(out, 16 * grid)))
        statuses = list(struct.iter_unpack('<5i', mod.device_read(status, 20 * grid)))
        return handles, statuses
    finally:
        mod.devmem_free(out)
        mod.devmem_free(status)


def classify(handles, statuses):
    timeouts = [i for i, status in enumerate(statuses) if status[0] == -1]
    no_work = [i for i, status in enumerate(statuses)
               if status[:2] == (0, 0)]
    canceled = [i for i, status in enumerate(statuses)
                if status[:2] == (0, 1)]
    unlaunched = [i for i, status in enumerate(statuses)
                  if status[0] == UNLAUNCHED]
    assert len(timeouts) + len(no_work) + len(canceled) + len(unlaunched) == len(statuses)
    assert not timeouts, f'{len(timeouts)} CTA(s) timed out waiting for the mbarrier'
    # A successful request can retire more pending work than the number of
    # replies consumed by already-running CTAs, so not every suppressed CTA
    # necessarily has a matching handle in this finite-size probe.
    assert len(canceled) <= len(unlaunched), (
        f'canceled={len(canceled)} never-launched={len(unlaunched)}')
    shape_ok = 0
    ctaid_matches = 0
    for i in canceled:
        handle, status = handles[i], statuses[i]
        if handle[1] == handle[3] == 0 and handle[2] == 1:
            shape_ok += 1
        if status[2:] == (handle[0], 0, 0):
            ctaid_matches += 1
    return {
        'no_work': len(no_work),
        'canceled': len(canceled),
        'unlaunched': len(unlaunched),
        'shape_ok': shape_ok,
        'ctaid_matches': ctaid_matches,
        'first_canceled': canceled[0] if canceled else None,
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        executable = work / 'probe'
        subprocess.run([NVCC, '-std=c++17', '-O3', '-arch=sm_120a',
                        SOURCE, '-o', executable], check=True)
        path, raw = extract_cubin(executable, work)
        section = load_kernel(str(path), SYMBOL)
        image = path.read_bytes()
        uget_pc, uget = next((i, inst) for i, inst in enumerate(raw.insts)
                             if 'UGETNEXTWORKID' in inst.text)
        native = assemble_flat(
            'UGETNEXTWORKID.SELFCAST [UR4], [UR5];[7:7:{}:12:1]')[0]
        assert (uget.lo, uget.hi) == native, (hex(uget.lo), hex(uget.hi), native)

        cases = [
            ('native-selfcast-W12EG', 'SELFCAST', '12:1'),
            ('selfcast-W1', 'SELFCAST', '1:0'),
            ('selfcast-W6', 'SELFCAST', '6:0'),
            ('selfcast-W6EG', 'SELFCAST', '6:1'),
            ('broadcast-W1', 'BROADCAST', '1:0'),
            ('broadcast-W6', 'BROADCAST', '6:0'),
            ('broadcast-W6EG', 'BROADCAST', '6:1'),
            ('broadcast-W12EG', 'BROADCAST', '12:1'),
        ]
        words = list(section.words)
        handles, statuses = run(image)
        baseline = handles[0], statuses[0]
        print(f'PC {uget_pc}: {uget.text}', flush=True)
        print(f'  native control [7:7:{{}}:12:1] handle={baseline[0]} status={baseline[1]}',
              flush=True)
        assert baseline[0] == (2, 0, 0, 0)
        assert baseline[1] == (0, 0, 0, 0, 0)
        for label, cast, timing in cases:
            words[uget_pc] = assemble_flat(
                f'UGETNEXTWORKID.{cast} [UR4], [UR5];[7:7:{{}}:{timing}]')[0]
            handles, statuses = run(replace_words(image, section, words))
            result = handles[0], statuses[0]
            print(f'  {label}: handle={result[0]} status={result[1]}', flush=True)
            assert result == baseline, label
            handles, statuses = run(replace_words(image, section, words), 2048)
            summary = classify(handles, statuses)
            print(f'  {label} grid=2048: no-work={summary["no_work"]} '
                  f'canceled={summary["canceled"]} '
                  f'unlaunched={summary["unlaunched"]} '
                  f'shape-ok={summary["shape_ok"]} '
                  f'ctaid-matches={summary["ctaid_matches"]}', flush=True)
            assert summary['canceled'] > 0, label
            assert summary['shape_ok'] == summary['canceled'], label
    print('PASS: UGETNEXTWORKID query_cancel reports no-work and successful-cancel handles')


if __name__ == '__main__':
    main()
