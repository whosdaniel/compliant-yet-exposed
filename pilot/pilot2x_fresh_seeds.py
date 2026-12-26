"""pilot2x_fresh_seeds.py -- diagnostic outside the R2 design.
Do the verdicts of pilot2u_hdbscan_sensitivity.py depend on the 50 seeds of E7? The six points compared in Section 6.4
(gamma = 0.75 and 0.5 in the synchronization sweep with two and five pools, and the two mild points) are run again on
seeds 50 to 1549 with the same generator, observer features, 80 settings, and Ward cuts. The best settings are picked
again on the new seeds. Seeds 0 to 49 run first and must reproduce the stored result; the script stops otherwise.
Run: CYE_FEATURES=count CYE_RESULTS=results_countonly python pilot2x_fresh_seeds.py
"""
import json, os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "1")
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from pilot2u_hdbscan_sensitivity import (e7_points, make, reassign, GRID, NAME, PUBLISHED, FEATURES, HDBSCAN,
                                         fcluster, ari, ward_tree, select_k_silhouette)

RES = os.environ.get("CYE_RESULTS") or os.path.join(os.path.dirname(__file__), "results")
LABELS = ["gamma=0.75 K=2", "gamma=0.75 K=5", "gamma=0.5 K=2", "gamma=0.5 K=5",
          "mild K2 (corr0.5, g0.75, W16, K2)", "mild K5 (corr0.5, g0.75, W16, K5)"]
POINT = {label: kw for _, label, kw in e7_points()}
FIRST, LAST = 50, 1549
SETTING_1 = (5, 1, "eom", "euclidean")                                     # default with min_samples = 1
KEEPS_DENSITY = [i for i, g in enumerate(GRID) if (g[0] if g[1] is None else g[1]) >= 3]   # 1 and 2 give single linkage


def one(job):
    label, s = job
    feat, true = make(POINT[label], s)
    Z = ward_tree(feat)
    khat, cut = select_k_silhouette(feat, Z, s)
    rows = []
    for g in GRID:
        h = HDBSCAN(min_cluster_size=g[0], min_samples=g[1], cluster_selection_method=g[2], metric=g[3],
                    copy=True).fit_predict(feat)
        rows.append((ari(true, h), ari(true, reassign(feat, h)), float(np.mean(h < 0))))
    return label, s, ari(true, fcluster(Z, POINT[label]["K"], criterion="maxclust")), ari(true, cut), khat, rows


def summarize(label, runs):
    runs = sorted(runs, key=lambda r: r[1])
    n = len(runs)
    true_k, sil, khat = (np.array([r[i] for r in runs], float) for i in (2, 3, 4))
    a = np.array([r[5] for r in runs])                                      # seeds x settings x (ARI, reassigned, noise)
    mean = a.mean(axis=0)
    i_def, i_one = GRID.index(PUBLISHED), GRID.index(SETTING_1)
    i_best = int(mean[:, 0].argmax())                                       # first in grid order on ties, as in pilot2u
    i_keep = max(KEEPS_DENSITY, key=lambda i: mean[i, 0])
    i_re = int(mean[:, 1].argmax())
    r6 = lambda x: round(float(x), 6)
    ms = lambda x: [r6(x.mean()), r6(x.std())]

    def deficit(i, col=0):
        d = sil - a[:, i, col]
        return [r6(d.mean()), r6(d.std(ddof=1) / np.sqrt(n))]               # mean and paired standard error
    pack = lambda i: {"setting": NAME(GRID[i]), "ari": r6(mean[i, 0]), "ari_reassigned": r6(mean[i, 1]),
                      "noise_frac": r6(mean[i, 2]), "deficit": deficit(i), "deficit_reassigned": deficit(i, 1)}
    d_def, d_keep, d_best = (deficit(i)[0] for i in (i_def, i_keep, i_best))
    return {"label": label, "n": n, "ward_true_k": ms(true_k), "ward_silhouette": ms(sil), "khat_mean": r6(khat.mean()),
            "default": pack(i_def), "min_samples_1": pack(i_one), "best": pack(i_best), "best_keeping_density": pack(i_keep),
            "best_reassigned": pack(i_re), "share_closed_by_best": r6(1 - d_best / d_def),
            "share_closed_keeping_density": r6(1 - d_keep / d_def),
            "attribution": "default settings" if d_best <= 0.05 else "density-based clustering"}


def main():
    assert FEATURES == "count", "run with CYE_FEATURES=count (the paper's downlink observer)"
    with ProcessPoolExecutor(max_workers=int(os.environ.get("CYE_WORKERS", "6"))) as ex:
        old = list(ex.map(one, [(l, s) for l in LABELS for s in range(50)], chunksize=5))
        stored = {p["label"]: p for p in json.load(open(os.path.join(RES, "pilot2u_hdbscan_sensitivity.json")))["points"]}
        e7 = [summarize(l, [r for r in old if r[0] == l]) for l in LABELS]
        for p in e7:
            st = stored[p["label"]]
            for mine, theirs in [(p["ward_true_k"][0], st["ward_true_k"][0]), (p["ward_silhouette"][0], st["ward_silhouette"][0]),
                                 (p["default"]["ari"], st["published"]["ari"]), (p["best"]["ari"], st["best_by_ari"]["ari"]),
                                 (p["best_reassigned"]["ari_reassigned"], st["best_by_reassigned_ari"]["ari_reassigned"])]:
                assert abs(mine - theirs) <= 1e-6, (p["label"], mine, theirs)
        print("seeds 0 to 49 reproduce the stored result", flush=True)
        new = list(ex.map(one, [(l, s) for l in LABELS for s in range(FIRST, LAST + 1)], chunksize=20))
    further = [summarize(l, [r for r in new if r[0] == l]) for l in LABELS]
    out = {"outside_design": True, "features": FEATURES, "grid_size": len(GRID), "seeds_e7": [0, 49],
           "seeds_further": [FIRST, LAST], "e7": e7, "further": further}
    json.dump(out, open(os.path.join(RES, "pilot2x_fresh_seeds.json"), "w"), indent=1)
    for a, b in zip(e7, further):
        for tag, p in (("E7", a), ("further", b)):
            print(f"{p['label'][:16]:16s} {tag:8s} true-K {p['ward_true_k'][0]:.3f} sil {p['ward_silhouette'][0]:.3f} | deficit default {p['default']['deficit'][0]:.3f} "
                  f"keep {p['best_keeping_density']['deficit'][0]:.3f} best {p['best']['deficit'][0]:.3f} (SE {p['best']['deficit'][1]:.3f}) -> {p['attribution']} | "
                  f"closed {p['share_closed_by_best']:.2f} | noise {p['default']['noise_frac']:.3f}->{p['min_samples_1']['noise_frac']:.3f} | best {p['best']['setting']}")
    print("saved ->", os.path.join(RES, "pilot2x_fresh_seeds.json"))


if __name__ == "__main__":
    main()
