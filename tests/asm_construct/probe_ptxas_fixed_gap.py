"""Compile sm_120 PTX and report encoded RAW gaps from the resulting cubin."""
import argparse
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path


def entry(name, body, store):
    return f"""
.visible .entry {name}(.param .u64 arg){{
    .reg .b32 a,b,c,d,x,y,z,h,l;
    .reg .b64 p,q,k;
    ld.param.u64 p,[arg];
    mov.u32 x,%tid.x;
    mad.wide.u32 p,x,16,p;
    ld.global.v4.b32 {{a,b,c,d}},[p];
    mov.b32 x,a; mov.b32 y,b; mov.b32 z,c;
    {body}
    {store}
    ret;
}}
"""


def source():
    text = '.version 8.7\n.target sm_120\n.address_size 64\n'
    fmas = ['fma.rn.f32 x,x,a,b;', 'fma.rn.f32 y,y,b,c;']
    for n in (1, 2):
        text += entry(f'fma{n}', '\n'.join(fmas[:n] * 12), 'st.global.v4.b32 [p],{x,y,z,d};')
    lop = 'lop3.b32 x,x,b,c,0x96;'
    mad = 'mad.lo.u32 x,x,b,c;'
    for name, ops in [('lop', lop), ('imad', mad), ('mixed', lop + mad)]:
        text += entry(name, (ops + '\n') * 12, 'st.global.u32 [p],x;')
    for name, op in [('packed_add', 'add.rn.f16x2 x,x,b;'),
                     ('packed_fma', 'fma.rn.f16x2 x,x,b,c;')]:
        text += entry(name, (op + '\n') * 12, 'st.global.u32 [p],x;')
    for half, updated, other in [('lo', 'l', 'h'), ('hi', 'h', 'l')]:
        step = (f'mad.lo.u32 {updated},b,d,{updated}; mov.b64 k,{{l,h}}; '
                f'mad.wide.u32 q,{other},c,k; mov.b64 {{l,h}},q;\n')
        text += entry('wide_' + half, 'mov.b32 l,a; mov.b32 h,b;\n' + step * 12,
                      'st.global.v2.b32 [p],{l,h};')
    return text


def one_shot_source():
    text = '.version 8.7\n.target sm_120\n.address_size 64\n'
    for half, word in [('lo', 'l'), ('hi', 'h')]:
        for tag, producer in [
            ('mad', f'mad.lo.u32 {word},b,d,{word};'),
            ('split', f'mul.lo.u32 x,b,d; add.u32 {word},x,{word};'),
            ('lop3', f'lop3.b32 {word},b,d,{word},0x96;'),
            ('ffma', f'fma.rn.f32 {word},b,d,{word};'),
            ('add', f'add.u32 {word},b,{word};'),
        ]:
            for use, multiplicand in [('only', 'a'), ('also_Ra', word)]:
                body = ('fma.rn.f32 l,a,c,d; fma.rn.f32 h,l,b,d; ' + producer
                        + f'mov.b64 k,{{l,h}}; mad.wide.u32 q,{multiplicand},c,k; mov.b64 {{l,h}},q;')
                text += entry(f'case_{tag}_{half}_{use}', body, 'st.global.v2.b32 [p],{l,h};')
    return text


def report_one_shot(listing):
    count = 0
    for name, section in re.findall(r'(?ms)^\.text\.(\w+):(.*?)(?=^\.text\.\w+:|\Z)', listing):
        _, tag, half, use = name.split('_', 3)
        ins = INS.findall(section)
        matches = []
        for (pc, producer, hi), (next_pc, consumer, next_hi) in zip(ins, ins[1:]):
            if not consumer.strip().startswith('IMAD.WIDE.U32 '):
                continue
            if int(next_pc, 16) != int(pc, 16) + 16 or any((int(h, 16) >> 52) & 63 for h in (hi, next_hi)):
                continue
            pop = producer.strip().split()[0]
            if pop != {'mad': 'IMAD', 'split': 'IMAD', 'lop3': 'LOP3.LUT', 'ffma': 'FFMA', 'add': 'IADD'}[tag]:
                continue
            rd = int(re.search(r' R(\d+),', producer)[1])
            _, ra, rb, rc = map(int, re.findall(r'\bR(\d+)\b', consumer))
            assert rd == rc + int(half == 'hi') and rd != rb and (rd == ra) == (use == 'also_Ra')
            matches.append((pop, (int(hi, 16) >> 41) & 31))
        if len(matches) != 1:
            raise ValueError(f'{name}: expected exactly one qualifying producer/WIDE pair')
        print(name, *matches[0], 'gap', matches[0][1] & 15)
        count += 1
    assert count == 20


INS = re.compile(r'/\*([0-9a-f]+)\*/\s+([^;\n]+?)\s*;\s*/\* 0x[0-9a-f]+ \*/\s*/\* (0x[0-9a-f]+) \*/')


def report(listing):
    tracked = {'FFMA', 'IMAD', 'IMAD.WIDE.U32', 'LOP3.LUT', 'HADD2', 'HFMA2'}
    for name, section in re.findall(r'(?ms)^\.text\.(\w+):(.*?)(?=^\.text\.\w+:|\Z)', listing):
        edges = Counter()
        last = {}
        t = 0
        for pc, ins, hi in INS.findall(section):
            pc, hi = int(pc, 16), int(hi, 16)
            op, _, args = ins.strip().partition(' ')
            ctrl = (hi >> 41) & 31
            req = (hi >> 52) & 63
            if req or op not in tracked:
                last.clear()
            if op in tracked:
                dst, *src = args.replace('.reuse', '').split(', ')
                if name.startswith('wide'):
                    low = int(src[-1][1:]) if op == 'IMAD.WIDE.U32' and re.fullmatch(r'R\d+', src[-1]) else None
                    for i, role in enumerate(('lo', 'hi')):
                        prev = last.get(f'R{low + i}') if low is not None else None
                        if prev and prev[0] == pc-16 and prev[1] == 'IMAD' and not prev[3]:
                            edges[role, prev[4], t-prev[2]] += 1
                else:
                    for r in set(src):
                        if r in last:
                            ppc, pop, pt, preq, pctrl = last[r]
                            if not preq:
                                edges[pop+'->'+op, (pc-ppc)//16, pctrl, t-pt] += 1
                last[dst] = (pc, op, t, req, ctrl)
                if op == 'IMAD.WIDE.U32':
                    last[f'R{int(dst[1:])+1}'] = last[dst]
            t += ctrl & 15
        if not edges:
            raise ValueError(f'{name}: no matching RAW found')
        print(name, sorted(edges.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ptxas', default='ptxas')
    parser.add_argument('--nvdisasm', default='nvdisasm')
    parser.add_argument('--one-shot', action='store_true', help='compare WIDE source roles without a recurrence')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        ptx, cubin = (Path(tmp)/n for n in ('probe.ptx', 'probe.cubin'))
        ptx.write_text(one_shot_source() if args.one_shot else source())
        subprocess.run([args.ptxas, '-O3', '-arch=sm_120', str(ptx), '-o', str(cubin)], check=True)
        listing = subprocess.check_output([args.nvdisasm, '-c', '-hex', str(cubin)], text=True)
        if args.one_shot:
            report_one_shot(listing)
        else:
            report(listing)


if __name__ == '__main__':
    main()
