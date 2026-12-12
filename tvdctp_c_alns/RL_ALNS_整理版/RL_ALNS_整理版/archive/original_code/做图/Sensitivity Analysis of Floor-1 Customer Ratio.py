import numpy as np
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

# ---- Font (Times-like with safe fallback) ----
preferred = ["Times New Roman", "Times", "Nimbus Roman", "Nimbus Roman No9 L", "TeX Gyre Termes", "DejaVu Serif"]
available = {f.name for f in fm.fontManager.ttflist}
font_choice = next((f for f in preferred if f in available), "DejaVu Serif")

plt.rcParams.update({
    "font.family": font_choice,
    "font.size": 12,
    "axes.labelsize": 13,
    "axes.titlesize": 13,
    "xtick.labelsize": 12,
    "ytick.labelsize": 12,
    "axes.linewidth": 1.2,
})

# ---- Data ----
floor_ratio = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7])
values = [
    [2205.53, 2298.90, 2946.49, 2435.30, 2456.07],
    [2230.39, 2280.73, 2782.58, 2416.53, 2451.65],
    [2293.82, 2521.35, 2819.72, 2509.87, 2324.17],
    [2130.64, 2386.16, 2481.75, 2589.45, 2727.23],
    [2490.87, 2363.22, 2250.18, 2868.62, 2389.02],
    [2549.90, 2476.23, 2894.58, 2429.27, 2304.50],
    [2516.60, 2451.76, 2924.42, 2473.13, 2379.05],
]

x_pos = np.arange(len(floor_ratio))

# ---- Figure: variance only (boxplot) ----
fig, ax = plt.subplots(figsize=(5, 4.4))

ax.boxplot(
    values,
    positions=x_pos,
    widths=0.35,   # slim boxes
    patch_artist=True,
    boxprops=dict(facecolor="white", edgecolor="black", linewidth=1.2),
    medianprops=dict(color="#ff7f0e", linewidth=1.6),
    whiskerprops=dict(color="black", linewidth=1.2),
    capprops=dict(color="black", linewidth=1.2),
    flierprops=dict(marker='o', markerfacecolor="white", markeredgecolor="black",
                    markersize=4.2, linestyle="none", linewidth=1.0)
)

ax.set_xlabel("Ratio of Floor-1 Customers")
ax.set_ylabel("Objective Value")
ax.set_xticks(x_pos)
ax.set_xticklabels([f"{r:.1f}" for r in floor_ratio])

# Styling to match journal example
ax.grid(False)
for sp in ax.spines.values():
    sp.set_color("black")
    sp.set_linewidth(1.2)
ax.tick_params(direction="out", length=4, width=1.1, colors="black")

ax.set_title("Sensitivity Analysis of Floor-1 Customer Ratio")

plt.tight_layout()
out_path = "floor1_ratio_variance_only_boxplot.png"
plt.savefig(out_path, dpi=300, bbox_inches="tight")
plt.show()

