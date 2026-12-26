"""pilot2y_new_seeds.py -- diagnostic outside the R2 design: the experiments repeated with new random numbers.
CYE_SEED_SHIFT=n adds n x 10,000,000 to every seed in the scripts. The experiments behind Tables 2, 3, 5, and 6 and Sections
6.1 to 6.3, 6.5, and 7.1 run for n = 1 to 20 (both observers), the HDBSCAN check of Table S5 for n = 1 to 20 (downlink
observer), E8 and the wider candidate range of Table S6 for n = 1 (downlink observer), and the fall in ARI from 768 to 3,072
DERs at 64 pools and 96 windows on seeds 20 to 119. The runs with n = 0 must reproduce the stored files. The summary is shown in
Supplementary Table S7.
Run: python pilot2y_new_seeds.py run new_seeds             (about four hours on 18 cores with 48 GB; resumes where it stopped)
     python pilot2y_new_seeds.py summary new_seeds results_countonly/pilot2y_new_seeds.json
The runs behind the stored summary: tar xzf results_newseeds/new_seeds_runs.tar.gz (unpacks to new_seeds/; its copies of the
HDBSCAN check leave out the per-setting grid, which the summary does not read).
"""
import glob, json, math, os, subprocess, sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from scipy.stats import t as student

HERE = os.path.dirname(os.path.abspath(__file__))
FAST = """pilot2_command_channel pilot2b_correlation pilot2c_sensitivity pilot2d_within_pool pilot2e_boundary pilot2f_nuisance
pilot2g_mechanism pilot2h_disaggregation pilot2i_metrics pilot2j_wsweep pilot2k_ari_curves pilot2m_psweep pilot2n_drift
pilot2o_fig_ari pilot2r_unknown_k""".split()
FALL = "import json, sys; from pilot2s_scale import run_one; print(json.dumps(run_one(int(sys.argv[1]), 64, 96, 'adverse', int(sys.argv[2]))))"


def child(script, dest, count, n, **extra):
    env = dict(os.environ, CYE_RESULTS=dest, CYE_SEED_SHIFT=str(n), OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               VECLIB_MAXIMUM_THREADS="1", MKL_NUM_THREADS="1", **extra)
    env.pop("CYE_FEATURES", None)
    if count:
        env["CYE_FEATURES"] = "count"
    os.makedirs(dest, exist_ok=True)
    return subprocess.run([sys.executable, *script], cwd=HERE, env=env, check=True, capture_output=True, text=True).stdout


def repeat(n, runs):
    for name, count in (("count", True), ("bi", False)):
        dest = os.path.join(runs, f"{name}_{n}")
        if os.path.exists(os.path.join(dest, "done")):
            continue
        for s in FAST + ([] if count else ["pilot2L_direction", "pilot2q_defense_factorial"]):
            child([s + ".py"], dest, count, n)
        child(["pilot2c_sensitivity.py"], dest, count, n, CYE_BG_NORM="der")
        open(os.path.join(dest, "done"), "w").close()


def fall(job, runs):
    return child(["-c", FALL, str(job[0]), str(job[1])], os.path.join(runs, "fall"), True, 0)


if len(sys.argv) < 3 or sys.argv[1] not in ("run", "summary"):
    sys.exit(__doc__)
RUNS, PUB = os.path.abspath(sys.argv[2]), HERE
if sys.argv[1] == "run":
    with ThreadPoolExecutor(max_workers=10) as ex:
        list(ex.map(lambda n: repeat(n, RUNS), range(21)))
        path = os.path.join(RUNS, "fall", "runs.jsonl"); os.makedirs(os.path.dirname(path), exist_ok=True)
        have = {(r["M"], r["seed"]) for r in map(json.loads, open(path))} if os.path.exists(path) else set()
        jobs = [(M, s) for M in (192, 384, 768, 1536, 3072) for s in range(20, 120) if (M, s) not in have]
        with open(path, "a") as fh:
            for line in ex.map(lambda j: fall(j, RUNS), jobs):
                fh.write(line); fh.flush()
    for n in range(21):                                     # eight worker processes each, so one after another
        if not os.path.exists(os.path.join(RUNS, f"count_{n}", "pilot2u_hdbscan_sensitivity.json")):
            child(["pilot2u_hdbscan_sensitivity.py"], os.path.join(RUNS, f"count_{n}"), True, n)
    child(["pilot2s_scale.py"], os.path.join(RUNS, "e8_1"), True, 1)                         # resumes from its own file
    child(["pilot2v_silhouette_range.py"], os.path.join(RUNS, "e8_1"), True, 1)              # the wider range of Table S6
    sys.exit()
OUT = sys.argv[3]
N = range(1, 21)
r6 = lambda x: round(float(x), 6)
load = lambda p: json.load(open(p))


def flat(a, p, o):
    if isinstance(a, dict):
        for k in a:
            flat(a[k], p + "/" + str(k), o)
    elif isinstance(a, list):
        for i, x in enumerate(a):
            flat(x, f"{p}[{i}]", o)
    elif isinstance(a, (int, float)) and not isinstance(a, bool):
        o[p] = float(a)
    return o


# 1. every stored number of the fast experiments against the 20 repeats; the exact reproduction with n = 0
SKIP = {"pilot2u_hdbscan_sensitivity.json"}                                # read separately below


def off(v, x):
    """distance of v from the mean of x, in standard deviations of that difference"""
    s = x.std(ddof=1)
    return (v - x.mean()) / (s * math.sqrt(1 + 1 / len(x))) if s > 1e-9 else math.nan


zs, held, same, files = [], [], True, 0
for d, s in (("count", "results_countonly"), ("bi", "results")):
    for f in sorted(glob.glob(os.path.join(RUNS, f"{d}_1", "*.json"))):
        b = os.path.basename(f)
        if b in SKIP:
            continue
        files += 1
        same &= load(os.path.join(RUNS, f"{d}_0", b)) == load(os.path.join(PUB, s, b))
        st = flat(load(os.path.join(PUB, s, b)), "", {})
        R = [flat(load(os.path.join(RUNS, f"{d}_{n}", b)), "", {}) for n in N]
        for k, v in st.items():
            x = np.array([r[k] for r in R if k in r])
            if len(x) == len(N) and x.std(ddof=1) > 1e-9:
                zs.append(off(v, x)); held.append([off(x[i], np.delete(x, i)) for i in range(len(x))])
zs, held = np.array(zs), np.abs(np.array(held))
# the same share for each repeat, judged against the other 19: what the spread of the repeats itself produces
heldout = {c: [float((held[~np.isnan(held[:, i]), i] > c).mean()) for i in range(len(N))] for c in (2, 3)}

# 2. the points quoted in the text
by = lambda rows, **kw: [r for r in rows if all(r.get(k) == v for k, v in kw.items())][0]
MET = lambda g, label: by(g("pilot2i_metrics.json")["points"], label=label)["ari"][0]
E7 = lambda g, label: by(g("pilot2r_unknown_k.json")["points"], label=label)
CUR = lambda g, sweep, **kw: by(g("pilot2k_ari_curves.json")[sweep], **kw)["ari"][0]
MILD2, MILD5 = "mild K2 (corr0.5, g0.75, W16, K2)", "mild K5 (corr0.5, g0.75, W16, K5)"
POINTS = [
    ("c = 0.9, γ = 1, 24 windows, 2 pools: ARI", "6.2", lambda g: CUR(g, "c_sweep_g1_W24_K2", c=0.9)),
    ("c = 0.99, γ = 1, 24 windows, 2 pools: ARI", "6.2", lambda g: CUR(g, "c_sweep_g1_W24_K2", c=0.99)),
    ("c = 0, γ = 0.5, 24 windows, 2 pools: ARI", "6.2", lambda g: CUR(g, "gamma_sweep_corr0_W24", gamma=0.5, K=2)),
    ("c = 0, γ = 0.5, 24 windows, 5 pools: ARI", "6.2", lambda g: CUR(g, "gamma_sweep_corr0_W24", gamma=0.5, K=5)),
    ("mild point, 2 pools: ARI", "6.2", lambda g: MET(g, MILD2)),
    ("mild point, 5 pools: ARI", "6.2", lambda g: MET(g, MILD5)),
    ("stressed point: ARI", "6.2", lambda g: MET(g, "SOC-budget (corr0.5, g0.5, W8, K5)")),
    ("pessimistic point: ARI", "6.2", lambda g: MET(g, "pessimistic (corr0.75,g0.5,W4,K5)")),
    ("stressed timing, 128 windows: ARI", "6.3", lambda g: by(g("pilot2j_wsweep.json"), W=128)["ari"][0]),
    ("mild point, 5 pools: ARI with K estimated", "6.4", lambda g: E7(g, MILD5)["ari_silK"][0]),
    ("mild point, 2 pools: ARI of HDBSCAN", "6.4", lambda g: E7(g, MILD2)["ari_hdbscan"][0]),
    ("batches of 8 commands: accuracy", "7.1", lambda g: g("pilot2_results.json")["E3_robustness"]["batch"][1][1]),
]
points = []
for name, sec, get in POINTS:
    st = get(lambda f: load(os.path.join(PUB, "results_countonly", f)))
    x = np.array([get(lambda f: load(os.path.join(RUNS, f"count_{n}", f))) for n in N])
    points.append({"point": name, "section": sec, "stored": r6(st), "new_mean": r6(x.mean()), "new_sd": r6(x.std(ddof=1))})

# 2b. the denser points of Table S5 (ten times as many DERs per pool): default HDBSCAN, silhouette cut, true K
F2U = "pilot2u_hdbscan_sensitivity.json"
same_u = [{k: v for k, v in q.items() if k != "grid"} for q in load(os.path.join(RUNS, "count_0", F2U))["points"]] == \
    [{k: v for k, v in q.items() if k != "grid"} for q in load(os.path.join(PUB, "results_countonly", F2U))["points"]]
DENSE = {"gamma=0.75 K=2 (M=240)", "gamma=0.75 K=5 (M=300)", "gamma=0.5 K=2 (M=240)", "gamma=0.5 K=5 (M=300)", "mild K2 (M=240)", "mild K5 (M=300)"}
vals = lambda q: [q["published"]["ari"], q["published"]["ari_reassigned"], q["ward_silhouette"][0], q["ward_true_k"][0]]
stu = {q["label"]: vals(q) for q in load(os.path.join(PUB, "results_countonly", F2U))["points"] if q["label"] in DENSE}
rep = [{q["label"]: vals(q) for q in load(os.path.join(RUNS, f"count_{n}", F2U))["points"] if q["label"] in DENSE} for n in N]
denser = {"columns": ["default, noise as one group", "default, noise joined", "silhouette cut", "true K"],
          **{lab: {"stored": [r6(v) for v in stu[lab]], "new_mean": [r6(np.mean([q[lab][i] for q in rep])) for i in range(4)],
                   "silhouette_above_default": sum(q[lab][2] > q[lab][0] for q in rep)} for lab in sorted(DENSE)}}

# 3. E8: the statements of Section 6.4, on the stored runs and on the repeat
MX = 49152


def e8(path):
    g = defaultdict(lambda: {"o": [], "s": [], "k": []})
    for line in open(path):
        r = json.loads(line)
        if r["M"] <= MX:
            c = g[(r["cond"], r["M"], r["K"], r["W"])]
            c["o"].append(r["ari_oracle"]); c["s"].append(r["ari_silK"]); c["k"].append(r["khat"])
    return g


def statements(g):
    m = lambda k, f="o": float(np.mean(g[k][f]))
    fav, adv = [k for k in g if k[0] == "favorable"], [k for k in g if k[0] == "adverse"]
    top = [(k, x) for k in g for x in g[k]["k"] if x == min(96, k[1] // 2)]
    few = [(k[2], x) for k in adv if k[3] == 24 and k[1] >= 3072 and k[2] >= 4 for x in g[k]["k"]]
    long_ = [k for k in adv if k[3] >= 48]
    lose = [k for k in long_ if m(k) - m(k, "s") > 0.05]
    grow = []
    for W in (24, 48, 96):
        for K in (2, 4, 8, 16, 32, 64):
            c = sorted(k for k in adv if k[2] == K and k[3] == W)
            if (K, W) != (64, 24):
                grow.append(m(c[-1]) > m(c[0]))
    ends = lambda K, W, f: [r6(m(c, f)) for c in (min(k for k in adv if k[2:] == (K, W)), max(k for k in adv if k[2:] == (K, W)))]
    return {"runs": sum(len(v["o"]) for v in g.values()), "configs": len(g),
            "fav_min_W24": r6(min(m(k) for k in fav if k[3] >= 24)),
            "fav_within_005": [sum(m(k) - m(k, "s") <= 0.05 for k in fav), len(fav)],
            "fav_beyond_005": sorted(k[1:] for k in fav if m(k) - m(k, "s") > 0.05),
            "top_384_2_12": [sum(x == 96 for x in g[("adverse", 384, 2, 12)]["k"]), len(g[("adverse", 384, 2, 12)]["k"])],
            "adv_largest_above_smallest": [sum(grow), len(grow)],
            "adv_max_W12": r6(max(m(k) for k in adv if k[3] <= 12)),
            "adv_max_W12_K16": r6(max(m(k) for k in adv if k[3] <= 12 and k[2] >= 16)),
            "two_pools_W6_ends": ends(2, 6, "o"),
            "k64_w96": {str(M): r6(m(("adverse", M, 64, 96))) for M in (768, 1536, 3072, 6144, 12288, 24576, 49152)},
            "k2_w24_largest": {str(M): [r6(m(("adverse", M, 2, 24))), r6(min(g[("adverse", M, 2, 24)]["o"]))] for M in (24576, 49152)},
            "largest_fleet_w96": {str(K): r6(m(("adverse", 49152, K, 96))) for K in (2, 16, 64)},
            "adv_strong_max_loss": r6(max(m(k) - m(k, "s") for k in adv if m(k) >= 0.9)),
            "short_max_loss": r6(max(m(k) - m(k, "s") for k in adv if k[3] <= 24)),
            "est_K16_W24_ends": ends(16, 24, "s"), "est_K16_W48_ends": ends(16, 48, "s"),
            "too_few": [sum(x < K for K, x in few), sum(x == 2 for _, x in few), len(few)],
            "top": len(top), "top_at_96": sum(x == 96 for _, x in top), "top_adverse": sum(k[0] == "adverse" for k, _ in top),
            "top_ari": [r6(np.mean([o for k in g for o, x in zip(g[k]["o"], g[k]["k"]) if x == min(96, k[1] // 2)])),
                        r6(np.mean([s for k in g for s, x in zip(g[k]["s"], g[k]["k"]) if x == min(96, k[1] // 2)]))],
            "long_max_gain": r6(max(m(k, "s") - m(k) for k in long_)),
            "long_max_gain_at": list(max(long_, key=lambda k: m(k, "s") - m(k))[1:]),
            "long_losing": len(lose), "long_losing_largest_fleet": max(k[1] for k in lose),
            "long_max_loss": r6(max(m(k) - m(k, "s") for k in lose)),
            "long_max_loss_3072": r6(max(m(k) - m(k, "s") for k in long_ if k[1] >= 3072)),
            "k64_w48_gain": [r6(f(m(k, "s") - m(k) for k in long_ if k[2:] == (64, 48) and 384 <= k[1] <= 6144)) for f in (min, max)]}


def wider(path):
    x = load(path)["extended"]; h, n = x["cap_hits_M_ge_384"], x["sample_non_hits_by_condition"]
    return {"at_96": h["n"], "moved_above_96": h["moved_above_96"], "ari": [h["ari_capped_mean"], h["ari_extended_mean"]],
            "sample": {c: [n[c]["moved_above_96"], n[c]["n"]] for c in ("favorable", "adverse")}}


A, B = e8(os.path.join(PUB, "results_countonly", "pilot2s_scale.jsonl")), e8(os.path.join(RUNS, "e8_1", "pilot2s_scale.jsonl"))
assert set(A) == set(B) and all(len(A[k]["o"]) == len(B[k]["o"]) for k in A), "the E8 repeat is not complete"
ze = []
for k in A:
    for f in "os":
        x, y = np.array(A[k][f]), np.array(B[k][f]); v = x.var(ddof=1) / len(x) + y.var(ddof=1) / len(y)
        if v > 1e-12:
            ze.append((x.mean() - y.mean()) / math.sqrt(v))
ze = np.array(ze)
dip = defaultdict(list)
for line in open(os.path.join(RUNS, "fall", "runs.jsonl")):
    r = json.loads(line); dip[r["M"]].append(r["ari_oracle"])
out = {"outside_design": True, "seed_shift": 10_000_000, "repeats": len(N), "files_compared": files,
       "zero_shift_reproduces_stored": bool(same and same_u),
       "fast": {"values": len(zs), "beyond_2sd": r6(np.mean(abs(zs) > 2)), "beyond_3sd": r6(np.mean(abs(zs) > 3)), "mean_z": r6(zs.mean()),
                "expected_beyond_2sd": r6(2 * student.sf(2, len(N) - 1)), "expected_beyond_3sd": r6(2 * student.sf(3, len(N) - 1)),
                "heldout_beyond_2sd": [r6(np.mean(heldout[2])), r6(max(heldout[2]))],
                "heldout_beyond_3sd": [r6(np.mean(heldout[3])), r6(max(heldout[3]))],
                "repeats_at_or_above_paper": [int(sum(h >= np.mean(abs(zs) > c) for h in heldout[c])) for c in (2, 3)]},
       "points": points, "denser_points": denser,
       "e8": {"max_fleet": MX, "means_compared": len(ze), "beyond_2se": r6(np.mean(abs(ze) > 2)), "mean_z": r6(ze.mean()),
              "stored": statements(A), "new": statements(B)},
       "wider_range": {k: wider(os.path.join(d, "pilot2v_silhouette_range.json")) for k, d in
                       (("stored", os.path.join(PUB, "results_countonly")), ("new", os.path.join(RUNS, "e8_1")))},
       "dip_seeds_20_119": {str(M): {"n": len(v), "ari": r6(np.mean(v)), "se": r6(np.std(v, ddof=1) / math.sqrt(len(v)))} for M, v in sorted(dip.items())}}
json.dump(out, open(OUT, "w"), indent=1, ensure_ascii=False)
print(json.dumps(out, indent=1, ensure_ascii=False)[:6000])
