"""pilot2v_silhouette_range.py -- post hoc check for Reviewer 1, round 2, question 2 (design fixed in
revision/design_R2_posthoc.md before this ran). The E8 silhouette rule chooses K among {2, ..., min(96, floor(M/2))}.
  (a) Breakdown of the runs whose choice reached the top of that range, from the stored per-run records.
  (b) Extended range: for every run that reached 96 with M >= 384, and for a fixed sample of 200 runs with M >= 384 that
      did not reach the cap (sampling seed 20261216, 100 per timing condition), the choice over
      {2, ..., min(floor(M/2), 768)} on the same Ward tree and the same silhouette subsample.
Because the stored choice is the best of the published range (ties to the smaller K), the extended choice is the stored
K unless some K above 96 scores strictly higher; only those silhouettes are computed. Each re-run first reproduces the
stored true-K and estimated-K ARI (five decimals) and stops otherwise.
Each extended run is appended to pilot2v_silhouette_range.runs.jsonl as it finishes and skipped on a restart. To bound
memory, fleets below 6,144 DERs run six at a time, 6,144 to 12,288 eight at a time, and larger fleets one at a time
(a 49,152-DER Ward tree needs about 21 GB). Workers are not recycled: with max_tasks_per_child the first session stalled
after its four workers had each finished 25 runs and no replacements started; those 100 finished runs were kept.
The 1,007 runs were completed in three sessions (logs/pilot2v_silhouette_range.session1.log to session3.log); the
second was stopped to raise the worker count. Each run is deterministic, so the session split does not affect results.
Run: CYE_FEATURES=count CYE_RESULTS=results_countonly python pilot2v_silhouette_range.py
"""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import json, random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np
from scipy.cluster.hierarchy import fcluster
from scipy.spatial.distance import pdist, squareform
from sklearn.metrics import silhouette_score
from pilot2_command_channel import FEATURES
from pilot2e_boundary import gen_joint
from pilot2i_metrics import ari
from pilot2r_unknown_k import ward_tree, KMAX_CAP, SIL_SUBSAMPLE
from pilot2s_scale import CONDS, JSONL
SEED_SHIFT = 10_000_000 * int(os.environ.get("CYE_SEED_SHIFT", "0"))  # 0: the stored results; n: the same experiment with new random numbers

EXT_CAP = 768
TIERS = ((0, 6144, 6), (6144, 24576, 8), (24576, 10 ** 9, 1))   # [M_lo, M_hi), workers
SAMPLE_SEED, SAMPLE_PER_COND = 20261216, 100
top = lambda M: min(KMAX_CAP, M // 2)


def breakdown(runs):
    hits = [r for r in runs if r["khat"] == top(r["M"])]
    by = lambda key: sorted(Counter(key(r) for r in hits).items(), key=lambda kv: str(kv[0]))
    cfg = lambda r: (r["cond"], r["M"], r["K"], r["W"])
    hit_cfgs = {cfg(r) for r in hits}
    in_hit_cfg_other = [r for r in runs if cfg(r) in hit_cfgs and r["khat"] != top(r["M"])]
    elsewhere = [r for r in runs if cfg(r) not in hit_cfgs]
    m = lambda rs, k: round(float(np.mean([r[k] for r in rs])), 6) if rs else None
    share = defaultdict(lambda: [0, 0])
    for r in runs:
        key = f"{r['cond']} W={r['W']} {'M>=192' if r['M'] >= 192 else 'M<192'}"
        share[key][0] += 1
        share[key][1] += r["khat"] == top(r["M"])
    return {
        "runs": len(runs), "hits": len(hits),
        "hits_at_96": sum(r["M"] >= 192 for r in hits), "hits_at_half_M": sum(r["M"] < 192 for r in hits),
        "by_condition": by(lambda r: r["cond"]), "by_W": by(lambda r: r["W"]), "by_M": by(lambda r: r["M"]),
        "by_K": by(lambda r: r["K"]),
        "share_of_runs_hitting": {k: {"runs": v[0], "hits": v[1], "share": round(v[1] / v[0], 6)} for k, v in sorted(share.items())},
        "hit_runs": {"true_k_ari": m(hits, "ari_oracle"), "estimated_k_ari": m(hits, "ari_silK"),
                     "true_k_ari_below_0.5": sum(r["ari_oracle"] < 0.5 for r in hits),
                     "true_k_ari_at_least_0.9": sum(r["ari_oracle"] >= 0.9 for r in hits)},
        "other_runs_same_configs": {"n": len(in_hit_cfg_other), "true_k_ari": m(in_hit_cfg_other, "ari_oracle"),
                                    "estimated_k_ari": m(in_hit_cfg_other, "ari_silK")},
        "runs_in_configs_without_hits": {"n": len(elsewhere), "true_k_ari": m(elsewhere, "ari_oracle"),
                                         "estimated_k_ari": m(elsewhere, "ari_silK")},
    }


def extend(r):
    corr, gamma = CONDS[r["cond"]]
    feat, true = gen_joint(corr=corr, gamma=gamma, M=r["M"], K=r["K"], W=r["W"], seed=r["seed"])
    Z = ward_tree(feat)
    a_true = ari(true, fcluster(Z, r["K"], criterion="maxclust"))
    lab0 = fcluster(Z, r["khat"], criterion="maxclust")
    a_cap = ari(true, lab0)
    assert round(a_true, 5) == r["ari_oracle"] and round(a_cap, 5) == r["ari_silK"], (r, a_true, a_cap)
    M = r["M"]
    if M <= SIL_SUBSAMPLE:
        idx = None
        S = squareform(pdist(feat, metric="euclidean"))
    else:
        idx = np.sort(np.random.default_rng(SEED_SHIFT + 10**6 + r["seed"]).choice(M, SIL_SUBSAMPLE, replace=False))
        S = squareform(pdist(feat[idx], metric="euclidean"))
    sil = lambda lab: silhouette_score(S, lab if idx is None else lab[idx], metric="precomputed")
    s_ref = sil(lab0)
    ext_top = min(M // 2, EXT_CAP)
    best_k, best_s = r["khat"], s_ref
    for k in range(KMAX_CAP + 1, ext_top + 1):
        lab = fcluster(Z, k, criterion="maxclust")
        sub = lab if idx is None else lab[idx]
        n = np.unique(sub).size
        if n < 2 or n > sub.size - 1:
            continue
        s = silhouette_score(S, sub, metric="precomputed")
        if s > best_s:
            best_k, best_s = k, s
    lab1 = fcluster(Z, best_k, criterion="maxclust")
    return {"cond": r["cond"], "M": M, "K": r["K"], "W": r["W"], "seed": r["seed"],
            "khat_capped": r["khat"], "khat_extended": int(best_k), "extended_top": ext_top,
            "at_extended_top": bool(best_k == ext_top), "clusters_at_extended": int(np.unique(lab1).size),
            "ari_true_k": round(float(a_true), 6), "ari_capped": round(float(a_cap), 6),
            "ari_extended": round(float(ari(true, lab1)), 6),
            "sil_capped": round(float(s_ref), 6), "sil_extended": round(float(best_s), 6)}


def summarize(rows):
    if not rows:
        return None
    d = np.array([x["ari_extended"] - x["ari_capped"] for x in rows])
    moved = [x for x in rows if x["khat_extended"] != x["khat_capped"]]
    return {"n": len(rows), "moved_above_96": len(moved), "at_extended_top": sum(x["at_extended_top"] for x in rows),
            "khat_extended_median": float(np.median([x["khat_extended"] for x in rows])),
            "ari_true_k_mean": round(float(np.mean([x["ari_true_k"] for x in rows])), 6),
            "ari_capped_mean": round(float(np.mean([x["ari_capped"] for x in rows])), 6),
            "ari_extended_mean": round(float(np.mean([x["ari_extended"] for x in rows])), 6),
            "ari_change_mean": round(float(d.mean()), 6), "ari_change_min": round(float(d.min()), 6),
            "ari_change_max": round(float(d.max()), 6), "ari_rose": int((d > 1e-9).sum()), "ari_fell": int((d < -1e-9).sum())}


def main():
    assert FEATURES == "count", "run with CYE_FEATURES=count (the paper's downlink observer)"
    runs = [json.loads(l) for l in open(JSONL) if l.strip()]
    runs.sort(key=lambda r: (r["cond"], r["M"], r["K"], r["W"], r["seed"]))
    out = {"design": "revision/design_R2_posthoc.md (SHA-256 af094cbb30471a280327ab44d478c4a2af4076b5f9695504a50372593b6ef079)",
           "post_hoc": True, "features": FEATURES, "extended_cap": EXT_CAP, "breakdown": breakdown(runs)}
    cap_hits = [r for r in runs if r["M"] >= 384 and r["khat"] == KMAX_CAP]
    rng = random.Random(SAMPLE_SEED)
    sample = []
    for cond in ("favorable", "adverse"):
        pool = [r for r in runs if r["cond"] == cond and r["M"] >= 384 and r["khat"] != KMAX_CAP]
        sample += rng.sample(pool, SAMPLE_PER_COND)
    key = lambda x: (x["cond"], x["M"], x["K"], x["W"], x["seed"])
    runs_path = os.path.join(os.path.dirname(JSONL), "pilot2v_silhouette_range.runs.jsonl")
    done = {}
    if os.path.exists(runs_path):
        for line in open(runs_path):
            if line.strip():
                x = json.loads(line); done[key(x)] = x
    todo = [r for r in cap_hits + sample if key(r) not in done]
    print(f"extended runs: {len(cap_hits) + len(sample)} in all, {len(done)} already done, {len(todo)} to run", flush=True)
    with open(runs_path, "a") as fh:
        for m_lo, m_hi, workers in TIERS:
            batch = sorted([r for r in todo if m_lo <= r["M"] < m_hi], key=lambda r: -r["M"])
            if not batch:
                continue
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(extend, r) for r in batch]
                for i, f in enumerate(as_completed(futs), 1):
                    x = f.result(); done[key(x)] = x
                    fh.write(json.dumps(x) + "\n"); fh.flush()
                    if i % 25 == 0 or i == len(batch):
                        print(f"  {i}/{len(batch)} done (M up to {batch[0]['M']})", flush=True)
    res = list(done.values())
    hit_keys = {key(r) for r in cap_hits}
    hit_rows = sorted([x for x in res if key(x) in hit_keys], key=key)
    sample_rows = sorted([x for x in res if key(x) not in hit_keys], key=key)
    by_W = {f"W={W}": summarize([x for x in hit_rows if x["W"] == W]) for W in sorted({x["W"] for x in hit_rows})}
    by_M = {f"M={M}": summarize([x for x in hit_rows if x["M"] == M]) for M in sorted({x["M"] for x in hit_rows})}
    out["extended"] = {"cap_hits_M_ge_384": summarize(hit_rows), "cap_hits_by_W": by_W, "cap_hits_by_M": by_M,
                       "sample_non_hits": summarize(sample_rows),
                       "sample_non_hits_by_condition": {c: summarize([x for x in sample_rows if x["cond"] == c])
                                                        for c in ("favorable", "adverse")},
                       "m192_hits_not_extendable": sum(r["M"] == 192 and r["khat"] == KMAX_CAP for r in runs),
                       "runs": {"cap_hits": hit_rows, "sample_non_hits": sample_rows}}
    path = os.path.join(os.path.dirname(JSONL), "pilot2v_silhouette_range.json")
    json.dump(out, open(path, "w"), indent=1)
    print(json.dumps({k: v for k, v in out["breakdown"].items() if k != "share_of_runs_hitting"}, indent=1))
    print(json.dumps({k: v for k, v in out["extended"].items() if k != "runs"}, indent=1))
    print("saved ->", path)


if __name__ == "__main__":
    main()
