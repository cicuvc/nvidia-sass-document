"""Render the three GPR dependency matrices from the sm_120 latency dump."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.patches import Rectangle

from parse_latencies import Latencies


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "notes" / "sm120"
# Use the same relative order across figures, even when a table aggregates
# an entire family (FXU_OPS, FMAI_OPS) or splits it into finer classes.
FAMILY_ORDER = (
    "FXU_OPS", "FXU_WITHOUT_DUALALU", "DUALALU_OPS", "FMAI_OPS",
    "FMAI_WITHOUT_VIADD", "OP_VIADD", "IMAD_OP", "FP16_OPS", "FMALITE_OPS",
    "CLMAD_OP", "IMMA_OP", "HMMA_QMMA_OP", "DMMA_OP",
)
TITLES = {
    "TRUE": ("RAW", "行是先发写者，列是后发读者"),
    "OUTPUT": ("WAW", "行是先发写者，列是后发写者"),
    "ANTI": ("WAR", "行是先发读者，列是后发写者"),
}
COLORS = LinearSegmentedColormap.from_list(
    "latency", ["#f2f6f6", "#d6e8e6", "#98cbc6", "#4c9897", "#266c77", "#123e54"]
)


def layout(table):
    rows, cols = table["rows"], table["cols"]
    row_names = [name for name, _, _ in rows]
    col_names = [name for name, _ in cols]
    common = set(row_names) & set(col_names)
    shared = [name for name in FAMILY_ORDER if name in common]
    assert set(shared) == common and len(set(row_names)) == len(rows)
    ri = [row_names.index(name) for name in shared]
    ri.extend(i for i, name in enumerate(row_names) if name not in common)
    # For tensor RAW, the first column takes the non-accumulator sources.
    # Keep one column per class on the diagonal; then append the Rc columns.
    ci = [col_names.index(name) for name in shared]
    extra = [i for name in shared for i, col in enumerate(col_names) if col == name and i not in ci]
    ci += extra
    ci.extend(i for i, name in enumerate(col_names) if name not in common)
    assert sorted(ri) == list(range(len(rows))) and sorted(ci) == list(range(len(cols)))
    assert all(cols[i][1] == ["Rc"] for i in extra)
    return ri, ci, len(shared), len(extra)


def draw(table, norm, catchall):
    dep = table["dep"]
    ri, ci, shared, extra = layout(table)
    rows, cols = table["rows"], table["cols"]
    labels = [cols[i][0] + (" · Rc" if cols[i][1] == ["Rc"] else "") for i in ci]
    values = [[int(rows[r][2][c]) for c in ci] for r in ri]
    nr, nc = len(ri), len(ci)
    cell, left, right, top, bottom = 0.45, 1.94, 0.85, 2.68, 1.48 if dep == "TRUE" else 1.03
    width, height = left + nc * cell + right, top + nr * cell + bottom
    fig = plt.figure(figsize=(width, height), facecolor="white")
    ax = fig.add_axes([left/width, bottom/height, nc*cell/width, nr*cell/height])
    ax.imshow(values, cmap=COLORS, norm=norm, interpolation="nearest")
    ax.set_xticks(range(nc), labels, rotation=59, ha="left", va="bottom",
                  rotation_mode="anchor", fontfamily="DejaVu Sans", fontsize=8)
    ax.set_yticks(range(nr), [rows[i][0] for i in ri], fontfamily="DejaVu Sans", fontsize=8.5)
    ax.xaxis.tick_top()
    ax.tick_params(length=0, pad=4)
    for spine in ax.spines.values():
        spine.set_visible(False)
    for x in range(nc + 1):
        ax.axvline(x - .5, color="white", lw=.7)
    for y in range(nr + 1):
        ax.axhline(y - .5, color="white", lw=.7)
    for j in range(shared):
        ax.add_patch(Rectangle((j-.47, j-.47), .94, .94, fill=False, ec="#a35328", lw=1.3))
    for boundary in [shared] + ([shared + extra] if extra else []):
        if boundary < nc:
            ax.axvline(boundary - .5, color="#364d54", lw=1.5)
    if shared < nr:
        ax.axhline(shared - .5, color="#364d54", lw=1.5)
    for r, row in enumerate(values):
        for c, value in enumerate(row):
            txt = ax.text(c, r, str(value), ha="center", va="center",
                          fontsize=10.3, fontfamily="DejaVu Sans",
                          color="white" if value >= 8 else "#122930")
            txt.set_gid(f"value-r{ri[r]}-c{ci[c]}")
    short, direction = TITLES[dep]
    def caption(x, y, s, **style):
        return fig.text(x/width, y/height, s, va="center", **style)
    caption(.17, height-.26, f"sm_120   TABLE_{dep}(GPR)   ·   {short}", size=16, weight="bold")
    caption(.17, height-.54, f"{direction}。左上 {shared} × {shared} 块按同类同序排列，棕框标出对角格。", size=9)
    bar = fig.add_axes([left/width, (bottom-.35)/height, 2.65/width, .105/height])
    cb = fig.colorbar(ax.images[0], cax=bar, orientation="horizontal")
    ticks = [1, 2, 4, 8, 16, 29]
    cb.set_ticks(ticks, labels=list(map(str, ticks)))
    cb.minorticks_off()
    cb.ax.tick_params(labelsize=8, length=2, pad=2)
    cb.outline.set_visible(False)
    caption(left+2.85, bottom-.30, "表定间隔（周期，对数色标）", size=8.5)
    if dep == "TRUE":
        caption(.17, .60, "Tensor 共有列取非 Rc 源，三个 Rc 列紧随方阵；右端四列仅出现在后发侧。", size=8.8)
        caption(.17, .30, f"另一张 TABLE_TRUE(GPR) 单列规则    {catchall}", size=8.8)
    fig.savefig(OUTPUT / f"sm120_gpr_{dep.lower()}_matrix.svg", metadata={"Date": None})
    plt.close(fig)


def main():
    tables = [t for t in Latencies(ROOT / "sm120_latencies.txt").tables
              if t["res"] == "GPR" and t["dep"] in TITLES]
    rules = [t for t in tables if len(t["rows"]) == len(t["cols"]) == 1]
    single, = rules
    row_name, _, (value,) = single["rows"][0]
    catchall = f"{row_name} → {single['cols'][0][0]}   {value} 周期"
    matrices = [t for t in tables if t is not single]
    upper = max(int(v) for t in tables for _, _, row in t["rows"] for v in row)
    assert sorted(t["dep"] for t in matrices) == sorted(TITLES) and upper == 29
    plt.rcParams.update({"font.family": ["DejaVu Sans", "Noto Sans CJK JP"],
                         "svg.fonttype": "none", "svg.hashsalt": "sm120-gpr-latencies"})
    for t in matrices:
        draw(t, LogNorm(vmin=1, vmax=upper), catchall)


if __name__ == "__main__":
    main()
