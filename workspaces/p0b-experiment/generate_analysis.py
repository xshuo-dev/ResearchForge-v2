"""Synthetic data generation and analysis for a small reproducible research task."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SEED = 20261106
N_TOTAL = 400
N_PER_GROUP = 200

rng = np.random.default_rng(SEED)

# Synthetic samples: x ~ normal(0,1); two groups of 200 each
x = rng.normal(0.0, 1.0, size=N_TOTAL)
group = np.array(["control"] * N_PER_GROUP + ["treatment"] * N_PER_GROUP)
noise = rng.normal(0.0, 0.5, size=N_TOTAL)

# y = 1.5*x + 2.0*(group == 'treatment') + noise
is_treatment = (group == "treatment").astype(float)
y = 1.5 * x + 2.0 * is_treatment + noise

sample_id = np.arange(N_TOTAL)

# Write dataset.csv
with open("dataset.csv", "w", encoding="utf-8") as f:
    f.write("sample_id,x,y,group\n")
    for sid, xi, yi, gi in zip(sample_id, x, y, group):
        f.write(f"{sid},{xi:.6f},{yi:.6f},{gi}\n")

# Per-group statistics
stats = {}
for g in ["control", "treatment"]:
    mask = group == g
    stats[g] = {
        "n": int(mask.sum()),
        "mean": float(y[mask].mean()),
        "std": float(y[mask].std(ddof=1)),
    }

# Write report.md
with open("report.md", "w", encoding="utf-8") as f:
    f.write(f"# Analysis report\n\n")
    f.write(f"Fixed seed: {SEED}\n\n")
    f.write(f"Row count: {N_TOTAL}\n\n")
    f.write("Per-group statistics\n\n")
    f.write("| group | n | mean(y) | std(y) |\n")
    f.write("|---|---|---|---|\n")
    for g in ["control", "treatment"]:
        s = stats[g]
        f.write(f"| {g} | {s['n']} | {s['mean']:.6f} | {s['std']:.6f} |\n")

# Render result.png
colors = {"control": "tab:blue", "treatment": "tab:orange"}
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4))
for g in ["control", "treatment"]:
    mask = group == g
    ax1.scatter(x[mask], y[mask], s=8, alpha=0.6, color=colors[g], label=g)
ax1.set_xlabel("x")
ax1.set_ylabel("y")
ax1.set_title("x vs y by group")
ax1.legend()

groups = ["control", "treatment"]
means = [stats[g]["mean"] for g in groups]
ax2.bar(groups, means, color=[colors[g] for g in groups])
ax2.set_ylabel("mean(y)")
ax2.set_title("Mean y per group")
ax2.set_ylim(0, max(means) * 1.2)

fig.tight_layout()
fig.savefig("result.png", dpi=150)
plt.close(fig)

print("OK rows=400 csv/dataset.png/md written")