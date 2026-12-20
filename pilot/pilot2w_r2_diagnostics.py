"""pilot2w_r2_diagnostics.py -- three diagnostics outside the R2 design (revision/design_R2_posthoc.md).
They check statements written in response to an internal review of the revision (2026-12-19). Ad hoc versions were run
during that review; this script reproduces them, and the supplementary material labels them as outside the design.
  (1) dense: at the dense points of pilot2u (c), the silhouette rule's choices over its range {2..min(96, M/2)}, and
      the ARI the rule gives when its candidates stop at the top that E7 used for the same pool count (12 for two pools,
      where E7 had M = 24; 15 for five pools, where E7 had M = 30).
  (2) cap: from the stored E8 runs and the extended choices of pilot2v, the mean estimated-minus-true-K ARI of every
      configuration, as published and with each cap-hit run's extended ARI in place of its capped ARI. Runs below the
      cap keep their stored value; the pilot2v sample shows that some of them would move as well.
  (3) pairs: at 3,072 DERs, 64 pools, 96 windows, adverse timing (20 seeds), the same-pool and cross-pool DER pairs that
      the Ward cut at the true K and the cut at the silhouette choice put in one cluster, and the pools each cut keeps whole.
Every recomputed run first reproduces the stored ARI (and, for E8, the stored choice) and stops otherwise.
Run: CYE_FEATURES=count CYE_RESULTS=results_countonly python pilot2w_r2_diagnostics.py
"""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.cluster.hierarchy import fcluster
from scipy.spatial.distance import pdist, squareform
from sklearn.metrics import silhouette_score
from pilot2_command_channel import SEEDS, FEATURES
from pilot2e_boundary import gen_joint
from pilot2i_metrics import ari
from pilot2r_unknown_k import ward_tree, select_k_silhouette, candidates, KMAX_CAP
from pilot2s_scale import CONDS, JSONL

RES = os.path.dirname(JSONL)
E7_TOP = {2: min(KMAX_CAP, 24 // 2), 5: min(KMAX_CAP, 30 // 2)}    # E7 fleet sizes: M = 24 (K = 2), 30 (K = 5)
r6 = lambda x: round(float(x), 6)


# (1) dense points -------------------------------------------------------------------------------------------------
def dense_point(item):
    label, kw = item
    K, M = kw["K"], kw["M"]
    rows = []
    for s in range(SEEDS):
        feat, true = gen_joint(seed=s, **kw)
        Z = ward_tree(feat)
        S = squareform(pdist(feat, metric="euclidean"))
        scores = []                                    # candidates in ascending order, degenerate cuts skipped
        for k in candidates(M):
            lab = fcluster(Z, k, criterion="maxclust")
            n = np.unique(lab).size
            if 2 <= n <= lab.size - 1:
                scores.append((k, silhouette_score(S, lab, metric="precomputed")))
        pick = lambda top: max([(sc, -k) for k, sc in scores if k <= top] or [(0, -2)])[1] * -1   # ties -> smallest K
        k96, ke7 = pick(KMAX_CAP), pick(E7_TOP[K])
        a96 = ari(true, fcluster(Z, k96, criterion="maxclust"))
        k_ref, lab_ref = select_k_silhouette(feat, Z, s)
        assert k_ref == k96, (label, s, k_ref, k96)
        rows.append({"seed": s, "khat": int(k96), "khat_e7_range": int(ke7),
                     "ari_true_k": ari(true, fcluster(Z, K, criterion="maxclust")), "ari_silhouette": a96,
                     "ari_silhouette_e7_range": ari(true, fcluster(Z, ke7, criterion="maxclust"))})
    kh = np.array([r["khat"] for r in rows])
    return {"label": label, "K": K, "M": M, "W": kw["W"], "corr": kw["corr"], "gamma": kw["gamma"],
            "candidate_top": min(KMAX_CAP, M // 2), "e7_range_top": E7_TOP[K],
            "ari_true_k": r6(np.mean([r["ari_true_k"] for r in rows])),
            "ari_silhouette": r6(np.mean([r["ari_silhouette"] for r in rows])),
            "ari_silhouette_e7_range": r6(np.mean([r["ari_silhouette_e7_range"] for r in rows])),
            "share_khat_96": r6(np.mean(kh == KMAX_CAP)), "share_khat_above_e7_top": r6(np.mean(kh > E7_TOP[K])),
            "share_khat_true": r6(np.mean(kh == K)), "khat_mean": r6(kh.mean()), "khat_median": float(np.median(kh)),
            "seeds": rows}


def dense():
    from pilot2u_hdbscan_sensitivity import dense_points
    items = [(label, kw) for _, label, kw in dense_points()]
    with ProcessPoolExecutor(max_workers=6) as ex:
        out = list(ex.map(dense_point, items))
    stored = {p["label"]: p for p in json.load(open(os.path.join(RES, "pilot2u_hdbscan_sensitivity.json")))["points"]}
    for r in out:
        st = stored[r["label"]]
        assert abs(r["ari_true_k"] - st["ward_true_k"][0]) <= 1e-6, (r["label"], r["ari_true_k"], st["ward_true_k"])
        assert abs(r["ari_silhouette"] - st["ward_silhouette"][0]) <= 1e-6, (r["label"], r["ari_silhouette"])
    return out


# (2) cap dependence from stored files ---------------------------------------------------------------------------------
def cap():
    runs = [json.loads(l) for l in open(JSONL) if l.strip()]
    ext = json.load(open(os.path.join(RES, "pilot2v_silhouette_range.json")))["extended"]["runs"]
    key = lambda x: (x["cond"], x["M"], x["K"], x["W"], x["seed"])
    hits = {key(x): x for x in ext["cap_hits"]}
    sample = {key(x): x for x in ext["sample_non_hits"]}
    cfg = defaultdict(list)
    for r in runs:
        h = hits.get(key(r))
        if h is not None:
            assert abs(h["ari_true_k"] - r["ari_oracle"]) <= 1e-5 and abs(h["ari_capped"] - r["ari_silK"]) <= 1e-5, (r, h)
        cfg[(r["cond"], r["M"], r["K"], r["W"])].append(
            {"pub": r["ari_silK"] - r["ari_oracle"], "true": r["ari_oracle"],
             "swap": (h["ari_extended"] - h["ari_true_k"]) if h else (r["ari_silK"] - r["ari_oracle"]),
             "hit": h is not None, "sampled": key(r) in sample,
             "sampled_moved": key(r) in sample and sample[key(r)]["khat_extended"] != sample[key(r)]["khat_capped"]})
    table = []
    for (cond, M, K, W), rs in sorted(cfg.items()):
        table.append({"cond": cond, "M": M, "K": K, "W": W, "seeds": len(rs), "cap_hits": sum(x["hit"] for x in rs),
                      "true_k_ari": r6(np.mean([x["true"] for x in rs])),
                      "diff_published": r6(np.mean([x["pub"] for x in rs])),
                      "diff_with_extended_hits": r6(np.mean([x["swap"] for x in rs])),
                      "sampled_non_hits": sum(x["sampled"] for x in rs),
                      "sampled_non_hits_moved": sum(x["sampled_moved"] for x in rs)})
    loses = lambda t, col, thr=-0.05: t[col] < thr
    w48 = [t for t in table if t["W"] >= 48]
    summary = {
        "W>=48 configs losing more than 0.05, published": [t for t in w48 if loses(t, "diff_published")],
        "W>=48 configs losing more than 0.05, with extended hits": [t for t in w48 if loses(t, "diff_with_extended_hits")],
        "W>=48, M>=3072: largest loss, published": min(t["diff_published"] for t in w48 if t["M"] >= 3072),
        "W>=48, M>=3072: largest loss, with extended hits": min(t["diff_with_extended_hits"] for t in w48 if t["M"] >= 3072),
        "adverse, K=64, W=48 by fleet size": [t for t in table if t["cond"] == "adverse" and t["K"] == 64 and t["W"] == 48],
        "favorable configs within 0.05, published": sum(t["diff_published"] >= -0.05 for t in table if t["cond"] == "favorable"),
        "favorable configs within 0.05, with extended hits":
            sum(t["diff_with_extended_hits"] >= -0.05 for t in table if t["cond"] == "favorable"),
        "favorable configs": sum(t["cond"] == "favorable" for t in table),
        "adverse configs with true-K ARI >= 0.9, largest loss, published":
            min(t["diff_published"] for t in table if t["cond"] == "adverse" and t["true_k_ari"] >= 0.9),
        "adverse configs with true-K ARI >= 0.9, largest loss, with extended hits":
            min(t["diff_with_extended_hits"] for t in table if t["cond"] == "adverse" and t["true_k_ari"] >= 0.9),
    }
    return {"summary": summary, "configs": table}


# (3) pair check at 3,072 DERs, 64 pools, 96 windows, adverse --------------------------------------------------------
def pair_counts(true, lab):
    _, t = np.unique(true, return_inverse=True)
    _, c = np.unique(lab, return_inverse=True)
    n = np.zeros((c.max() + 1, t.max() + 1), dtype=np.int64)
    np.add.at(n, (c, t), 1)
    ch2 = lambda a: int((a * (a - 1) // 2).sum())
    together, same_pool_together = ch2(n.sum(axis=1)), ch2(n)
    pool_size = n.sum(axis=0)
    whole = (n == pool_size[None, :])                  # cluster i holds every member of pool j
    return {"same_pool_pairs_together": same_pool_together, "cross_pool_pairs_together": together - same_pool_together,
            "same_pool_pairs": ch2(pool_size), "clusters": int(n.shape[0]),
            "pools_kept_whole": int(whole.any(axis=0).sum()),
            "clusters_holding_two_or_more_whole_pools": int((whole.sum(axis=1) >= 2).sum())}


def pair_run(seed, M=3072, K=64, W=96, cond="adverse"):
    corr, gamma = CONDS[cond]
    feat, true = gen_joint(corr=corr, gamma=gamma, M=M, K=K, W=W, seed=seed)
    Z = ward_tree(feat)
    lab_k = fcluster(Z, K, criterion="maxclust")
    khat, lab_s = select_k_silhouette(feat, Z, seed)
    return {"seed": seed, "khat": int(khat), "ari_true_k": ari(true, lab_k), "ari_silhouette": ari(true, lab_s),
            "true_k_cut": pair_counts(true, lab_k), "silhouette_cut": pair_counts(true, lab_s)}


def pairs():
    with ProcessPoolExecutor(max_workers=4) as ex:
        out = list(ex.map(pair_run, range(20)))
    stored = {r["seed"]: r for r in (json.loads(l) for l in open(JSONL) if l.strip())
              if (r["M"], r["K"], r["W"], r["cond"]) == (3072, 64, 96, "adverse")}
    assert len(stored) == 20
    for r in out:
        st = stored[r["seed"]]
        assert (r["khat"], round(r["ari_true_k"], 5), round(r["ari_silhouette"], 5)) == \
               (st["khat"], st["ari_oracle"], st["ari_silK"]), (r["seed"], st)
    tot = lambda cut, k: sum(r[cut][k] for r in out)
    fp_k, fp_s = tot("true_k_cut", "cross_pool_pairs_together"), tot("silhouette_cut", "cross_pool_pairs_together")
    tp_k, tp_s = tot("true_k_cut", "same_pool_pairs_together"), tot("silhouette_cut", "same_pool_pairs_together")
    return {"config": {"M": 3072, "K": 64, "W": 96, "cond": "adverse", "seeds": 20},
            "khat_mean": r6(np.mean([r["khat"] for r in out])),
            "khat_range": [min(r["khat"] for r in out), max(r["khat"] for r in out)],
            "ari_true_k_mean": r6(np.mean([r["ari_true_k"] for r in out])),
            "ari_silhouette_mean": r6(np.mean([r["ari_silhouette"] for r in out])),
            "cross_pool_pairs_together": {"true_k_cut": fp_k, "silhouette_cut": fp_s, "share_removed": r6(1 - fp_s / fp_k)},
            "same_pool_pairs_together": {"true_k_cut": tp_k, "silhouette_cut": tp_s, "share_kept": r6(tp_s / tp_k)},
            "same_pool_pairs": tot("true_k_cut", "same_pool_pairs"),
            "pools_kept_whole": {"true_k_cut": tot("true_k_cut", "pools_kept_whole"),
                                 "silhouette_cut": tot("silhouette_cut", "pools_kept_whole"), "pools": 20 * 64},
            "clusters_holding_two_or_more_whole_pools": {"true_k_cut": tot("true_k_cut", "clusters_holding_two_or_more_whole_pools"),
                                                         "silhouette_cut": tot("silhouette_cut", "clusters_holding_two_or_more_whole_pools")},
            "runs": [{**r, "ari_true_k": r6(r["ari_true_k"]), "ari_silhouette": r6(r["ari_silhouette"])} for r in out]}


def main():
    assert FEATURES == "count", "run with CYE_FEATURES=count (the paper's downlink observer)"
    out = {"design": "outside revision/design_R2_posthoc.md; diagnostics prompted by the internal review of 2026-12-19",
           "post_hoc": True, "features": FEATURES}
    out["dense"] = dense()
    for r in out["dense"]:
        r["seeds"] = [{**x, **{k: r6(x[k]) for k in ("ari_true_k", "ari_silhouette", "ari_silhouette_e7_range")}}
                      for x in r["seeds"]]
        print(f"[dense] {r['label']:<24} trueK {r['ari_true_k']:.3f} sil(96) {r['ari_silhouette']:.3f} "
              f"sil(E7 range {r['e7_range_top']}) {r['ari_silhouette_e7_range']:.3f}  K_hat=96 in {r['share_khat_96']:.0%}, "
              f"mean K_hat {r['khat_mean']:.1f}", flush=True)
    out["cap"] = cap()
    print(json.dumps(out["cap"]["summary"], indent=1), flush=True)
    out["pairs"] = pairs()
    print(json.dumps({k: v for k, v in out["pairs"].items() if k != "runs"}, indent=1))
    path = os.path.join(RES, "pilot2w_r2_diagnostics.json")
    json.dump(out, open(path, "w"), indent=1)
    print("saved ->", path)


if __name__ == "__main__":
    main()
