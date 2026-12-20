"""pilot2u_hdbscan_sensitivity.py -- post hoc check for Reviewer 1, round 2, question 1 (design fixed in
revision/design_R2_posthoc.md before this ran). HDBSCAN on the E7 points:
  (a) an 80-setting grid: min_cluster_size {2..6} x min_samples {1, 2, 3, None} x selection {eom, leaf}
      x metric {euclidean, manhattan}, other parameters at their scikit-learn defaults;
  (b) noise reassignment: each noise point joins the cluster of its nearest non-noise point (Euclidean);
  (c) ten times as many DERs per pool at the synchronization sweep and the two mild points.
Same generators, seeds (0..49), and observer features as E7. The published setting must reproduce the stored E7
HDBSCAN ARI, and the Ward columns the stored true-K and silhouette ARI (checked; the script stops otherwise).
Run: CYE_FEATURES=count CYE_RESULTS=results_countonly python pilot2u_hdbscan_sensitivity.py
"""
import itertools, json, os
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.cluster.hierarchy import fcluster
from scipy.spatial.distance import cdist
from sklearn.cluster import HDBSCAN
from pilot2_command_channel import gen, SEEDS, FEATURES
from pilot2e_boundary import gen_joint
from pilot2i_metrics import ari
from pilot2r_unknown_k import ward_tree, select_k_silhouette

RES = os.environ.get("CYE_RESULTS") or os.path.join(os.path.dirname(__file__), "results")
GRID = list(itertools.product([2, 3, 4, 5, 6], [1, 2, 3, None], ["eom", "leaf"], ["euclidean", "manhattan"]))
PUBLISHED = (5, None, "eom", "euclidean")
NAME = lambda g: f"mcs={g[0]} ms={g[1]} {g[2]} {g[3]}"


def e7_points():
    """The E7 points, defined exactly as in pilot2r_unknown_k.main()."""
    pts = []
    for label, kw in [
        ("headline (corr0, g1, W24, K2)",      dict(corr=0.0,  gamma=1.0,  W=24, K=2, M=24)),
        ("mild K2 (corr0.5, g0.75, W16, K2)",  dict(corr=0.5,  gamma=0.75, W=16, K=2, M=24)),
        ("mild K5 (corr0.5, g0.75, W16, K5)",  dict(corr=0.5,  gamma=0.75, W=16, K=5, M=30)),
        ("SOC-budget (corr0.5, g0.5, W8, K5)", dict(corr=0.5,  gamma=0.5,  W=8,  K=5, M=30)),
        ("battery (corr0.75, g0.5, W8, K5)",   dict(corr=0.75, gamma=0.5,  W=8,  K=5, M=30)),
        ("pessimistic (corr0.75,g0.5,W4,K5)",  dict(corr=0.75, gamma=0.5,  W=4,  K=5, M=30)),
    ]:
        pts.append(("P1", label, kw))
    for c in [0.0, 0.5, 0.9, 0.99, 1.0]:
        pts.append(("P2", f"corr={c}", dict(corr=c, gamma=1.0, W=24, K=2, M=24)))
    for K, M in [(2, 24), (5, 30)]:
        for g in [1.0, 0.75, 0.5, 0.25, 0.0]:
            pts.append(("P3", f"gamma={g} K={K}", dict(corr=0.0, gamma=g, W=24, K=K, M=M)))
    for K in [2, 3, 4, 5, 6, 8]:
        pts.append(("P4", f"K={K} (M={max(24, 6 * K)})", dict(corr=0.0, gamma=1.0, W=24, K=K, M=max(24, 6 * K))))
    for W in [4, 8, 16, 24, 48]:
        pts.append(("P5", f"W={W} K=5", dict(corr=0.0, gamma=1.0, W=W, K=5, M=30)))
    for K in [2, 3, 5, 8]:
        pts.append(("P6", f"no-structure K={K} (M={max(24, 6 * K)})", dict(no_pools=True, K=K, M=max(24, 6 * K))))
    return pts


def dense_points():
    """(c): the synchronization sweep and the mild points with ten times as many DERs per pool."""
    pts = []
    for K, M in [(2, 240), (5, 300)]:
        for g in [1.0, 0.75, 0.5, 0.25, 0.0]:
            pts.append(("C-sync", f"gamma={g} K={K} (M={M})", dict(corr=0.0, gamma=g, W=24, K=K, M=M)))
    pts.append(("C-mild", "mild K2 (M=240)", dict(corr=0.5, gamma=0.75, W=16, K=2, M=240)))
    pts.append(("C-mild", "mild K5 (M=300)", dict(corr=0.5, gamma=0.75, W=16, K=5, M=300)))
    return pts


def make(kw, s):
    if kw.get("no_pools"):
        return gen(no_pools=True, K=kw["K"], M=kw["M"], seed=s)
    return gen_joint(seed=s, **kw)


def reassign(feat, h):
    """Noise points join the cluster of their nearest non-noise point; a fit without clusters stays one group."""
    core = np.where(h >= 0)[0]
    noise = np.where(h < 0)[0]
    if core.size == 0 or noise.size == 0:
        return h
    lab = h.copy()
    lab[noise] = h[core][cdist(feat[noise], feat[core]).argmin(axis=1)]
    return lab


def run_point(item):
    group, label, kw = item
    K = kw["K"]
    acc = {g: {"ari": [], "ari_reassigned": [], "noise": [], "clusters": []} for g in GRID}
    w_true, w_sil = [], []
    for s in range(SEEDS):
        feat, true = make(kw, s)
        Z = ward_tree(feat)
        w_true.append(ari(true, fcluster(Z, K, criterion="maxclust")))
        w_sil.append(ari(true, select_k_silhouette(feat, Z, s)[1]))
        for g in GRID:
            h = HDBSCAN(min_cluster_size=g[0], min_samples=g[1], cluster_selection_method=g[2], metric=g[3],
                        copy=True).fit_predict(feat)
            acc[g]["ari"].append(ari(true, h))
            acc[g]["ari_reassigned"].append(ari(true, reassign(feat, h)))
            acc[g]["noise"].append(float(np.mean(h < 0)))
            acc[g]["clusters"].append(int(np.unique(h[h >= 0]).size))
    mean = {g: {k: float(np.mean(v)) for k, v in d.items()} for g, d in acc.items()}
    sd = {g: float(np.std(acc[g]["ari"])) for g in GRID}
    best = max(GRID, key=lambda g: mean[g]["ari"])                    # first in grid order on ties
    best_re = max(GRID, key=lambda g: mean[g]["ari_reassigned"])
    grid_ari = np.array([mean[g]["ari"] for g in GRID])
    r6 = lambda x: round(float(x), 6)
    pack = lambda g: {"setting": NAME(g), "ari": r6(mean[g]["ari"]), "ari_sd": r6(sd[g]),
                      "ari_reassigned": r6(mean[g]["ari_reassigned"]), "noise_frac": r6(mean[g]["noise"]),
                      "clusters": r6(mean[g]["clusters"])}
    return {"group": group, "label": label, "K": K, "M": kw["M"], "W": kw.get("W", 24),
            "corr": kw.get("corr"), "gamma": kw.get("gamma"),
            "ward_true_k": [r6(np.mean(w_true)), r6(np.std(w_true))],
            "ward_silhouette": [r6(np.mean(w_sil)), r6(np.std(w_sil))],
            "published": pack(PUBLISHED), "best_by_ari": pack(best), "best_by_reassigned_ari": pack(best_re),
            "grid_ari_median": r6(np.median(grid_ari)), "grid_ari_min": r6(grid_ari.min()), "grid_ari_max": r6(grid_ari.max()),
            "grid": [pack(g) for g in GRID]}


def main():
    assert FEATURES == "count", "run with CYE_FEATURES=count (the paper's downlink observer)"
    items = e7_points() + dense_points()
    with ProcessPoolExecutor(max_workers=8) as ex:
        rows = list(ex.map(run_point, items))
    # the published setting and the Ward columns must reproduce the stored E7 values
    stored = {p["label"]: p for p in json.load(open(os.path.join(RES, "pilot2r_unknown_k.json")))["points"]}
    for r in rows:
        if r["group"].startswith("C-"):
            continue
        st = stored[r["label"]]
        for mine, theirs in [(r["published"]["ari"], st["ari_hdbscan"][0]), (r["ward_true_k"][0], st["ari_oracle"][0]),
                             (r["ward_silhouette"][0], st["ari_silK"][0])]:
            assert abs(mine - theirs) <= 1e-6, (r["label"], mine, theirs)
    out = {"design": "revision/design_R2_posthoc.md (SHA-256 af094cbb30471a280327ab44d478c4a2af4076b5f9695504a50372593b6ef079)",
           "post_hoc": True, "features": FEATURES, "n_seeds": SEEDS, "grid_size": len(GRID),
           "published_setting": NAME(PUBLISHED), "points": rows}
    json.dump(out, open(os.path.join(RES, "pilot2u_hdbscan_sensitivity.json"), "w"), indent=1)
    for r in rows:
        print(f"[{r['group']:<6}] {r['label']:<38} ward_sil={r['ward_silhouette'][0]:.3f} published={r['published']['ari']:.3f} "
              f"(noise {r['published']['noise_frac']:.2f}, reassigned {r['published']['ari_reassigned']:.3f}) "
              f"best={r['best_by_ari']['ari']:.3f} [{r['best_by_ari']['setting']}] grid median {r['grid_ari_median']:.3f}")
    print("saved ->", os.path.join(RES, "pilot2u_hdbscan_sensitivity.json"))


if __name__ == "__main__":
    main()
