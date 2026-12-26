"""
pilot2b_correlation.py — award-timing correlation sweep, clustering accuracy only. The paper reports the ARI of
this sweep, which comes from pilot2k_ari_curves.py and pilot2o_fig_ari.py.

Co-membership recovery requires that pools have DISTINGUISHABLE award timing. As the award schedules across
pools become correlated, the side-channel must decay to chance. The script sweeps an explicit correlation knob
and reports mean +/- SD over many seeds.

corr MECHANISM (interpolates the two E2 regimes of pilot2_command_channel.py): a Gaussian copula. Each pool's
per-window latent mixes a shared draw and its own draw, and the window is awarded where the latent is high.
    corr = 0 -> independent per-pool schedules  == E2 "real" (distinct windows) -> acc -> 1
    corr = 1 -> all pools copy one schedule      == E2 "function-only" confound  -> acc -> chance
Channel params and the clustering/accuracy machinery are imported from pilot2_command_channel
so this sweep is identical to the headline testbed except for the correlation knob.
"""
from __future__ import annotations
import json, os
import numpy as np
from scipy.stats import norm
from pilot2_command_channel import (
    LAM_ACT, LAM_IDLE, SZ_ACT, SZ_ACT_SD, SZ_IDLE, SZ_IDLE_SD, SEEDS,
    _z, cluster, accuracy, ci95,
)

from pilot2_command_channel import observed_features  # amendment 1 feature switch
SEED_SHIFT = 10_000_000 * int(os.environ.get("CYE_SEED_SHIFT", "0"))  # 0: the stored results; n: the same experiment with new random numbers
RES = os.environ.get("CYE_RESULTS") or os.path.join(os.path.dirname(__file__), "results"); os.makedirs(RES, exist_ok=True)


def gen_corr(corr, M=24, K=2, W=24, p_award=0.5, seed=0):
    """Per-DER x per-window observables (count, mean_size) with a controllable cross-pool
    award-timing CORRELATION (`corr` = correlation of the pools' latents in a Gaussian
    copula). Each pool's per-window activity latent g_k = sqrt(corr)*shared + sqrt(1-corr)*own;
    a window is active where g_k exceeds the p_award quantile. corr=0 -> independent schedules
    (E2 'real'); corr=1 -> all pools share one schedule (E2 'function-only') -> chance."""
    rng = np.random.default_rng(SEED_SHIFT + seed)
    pools = np.array([i % K for i in range(M)]); rng.shuffle(pools)
    thr = norm.ppf(1.0 - p_award)                        # active-window threshold (=0 at p_award=0.5)
    z_shared = rng.standard_normal(W)                    # latent common to all pools
    pool_sched = {}
    for k in range(K):
        z_own = rng.standard_normal(W)                   # pool-specific latent
        g = np.sqrt(corr) * z_shared + np.sqrt(1.0 - corr) * z_own   # cross-pool latent corr = corr
        pool_sched[k] = g > thr
    active = np.array([pool_sched[pools[i]] for i in range(M)])
    count = np.where(active, LAM_ACT, LAM_IDLE).astype(float)
    size = np.where(active, SZ_ACT, SZ_IDLE).astype(float)
    count = rng.poisson(np.clip(count, 1, None)).astype(float)            # sampling noise
    size = size + rng.normal(0, np.where(active, SZ_ACT_SD, SZ_IDLE_SD))
    feat = observed_features(_z(count), _z(size))
    return feat, pools


def main():
    corrs = [0.0, 0.25, 0.5, 0.75, 0.9, 0.95, 0.98, 0.99, 1.0]   # fine near 1.0 to locate the knee
    K = 2; chance = 1.0 / K
    out = []
    print("=" * 72)
    print(f"PILOT 2b — award-timing correlation sweep. chance = {chance}")
    print(f"Monte-Carlo: mean +/- SD over {SEEDS} seeds/point. corr 0=distinct .. 1=identical.")
    print("=" * 72)
    print(f"{'corr':>6} {'acc':>7} {'±sd':>7} {'±ci95':>7}")
    for cr in corrs:
        accs = []
        for s in range(SEEDS):
            feat, pools = gen_corr(cr, K=K, seed=s)
            pred = cluster(feat, K)
            accs.append(accuracy(pools, pred, K))
        m, sd = float(np.mean(accs)), float(np.std(accs))
        out.append([cr, round(m, 6), round(sd, 6)])
        print(f"{cr:>6.2f} {m:>7.3f} {sd:>7.3f} {ci95(sd):>7.3f}")
    json.dump(out, open(os.path.join(RES, "pilot2b_correlation.json"), "w"), indent=2)
    print("\n-> co-membership accuracy decays to chance as cross-pool award timing correlates.")
    print("   This is the empirical form of the award-timing condition: the attack survives only")
    print("   where pools have distinguishable award windows (moderate corr).")
    print(f"saved -> {RES}/pilot2b_correlation.json")


if __name__ == "__main__":
    main()
