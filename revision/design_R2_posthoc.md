# Design: post hoc checks for Reviewer 1, round 2 (revision R2)

Written before any of these checks is run. The E7 and E8 design did not include them, so the paper and the supplementary
material label them post hoc. Nothing in the published results is recomputed or changed: same generators, seeds, grids,
downlink observer (CYE_FEATURES=count), and estimators. Unfavorable outcomes are reported as they come.

## Q1. HDBSCAN configuration and noise labeling

Published configuration (E7): scikit-learn 1.9.0 `HDBSCAN(min_cluster_size=5, copy=True)`, every other parameter at its
default: `min_samples=None` (equal to min_cluster_size), `metric="euclidean"`, `cluster_selection_method="eom"`,
`cluster_selection_epsilon=0.0`, `alpha=1.0`, `allow_single_cluster=False`, `max_cluster_size=None`. Noise points
(label -1) are scored as one group for ARI. Features: each DER's per-window record count over W windows, standardized per
DER (the same vectors the Ward methods use).

Points: the published E7 points (groups P1 to P6), seeds 0 to 49.

(a) Sensitivity grid, 80 settings: `min_cluster_size` in {2, 3, 4, 5, 6} x `min_samples` in {1, 2, 3, None} x
`cluster_selection_method` in {eom, leaf} x `metric` in {euclidean, manhattan}; all other parameters at their defaults.
Per setting and point: mean ARI (noise as one group), mean noise fraction, mean number of clusters.

(b) Noise reassignment: in every fit that finds at least one cluster, each noise point joins the cluster of its nearest
non-noise point (Euclidean); ARI is recomputed. This separates the cost of the noise label itself from the partition that
HDBSCAN finds. A fit with no cluster stays one group (ARI 0).

(c) Density: the synchronization sweep (gamma in {1, 0.75, 0.5, 0.25, 0}, c = 0, W = 24) and the two mild points, rerun with
ten times as many DERs per pool (M = 240 for K = 2, M = 300 for K = 5), with the published setting and with the best
grid setting, next to Ward at the true K and Ward with silhouette selection.

Reported per point: the published setting; the median and range over the grid; and the best setting chosen with knowledge
of the true labels. The last is an upper bound that an attacker without labels cannot reach.

Interpretation rule: where the label-chosen best setting comes within 0.05 ARI of Ward with silhouette selection, the
published setting's deficit is attributed to hyperparameter choice; where even that setting stays more than 0.05 below, the
deficit is attributed to density-based clustering on these features. Noise reassignment shows how much of the deficit is
the noise label; (c) shows whether denser pools change the picture.

## Q2. Silhouette candidate range and boundary hits

Rule as published: candidates {2, ..., min(96, floor(M/2))}; the highest silhouette wins, ties go to the smaller K,
candidates whose cut is degenerate for silhouette are skipped, fallback K = 2; above 6,144 DERs the silhouette is computed
on one fixed random subsample of 6,144 points (seed 10^6 + seed). Rationale recorded when E8 was designed (2026-10-27):
the grid's pool count reaches 64 and the rule must not depend on the true K, so the cap sits above 64 with room for
over-estimation (96 = 1.5 x 64); floor(M/2) keeps candidates at no more than one cluster per two DERs.

(a) Breakdown of the 942 boundary hits from the stored per-run records (downlink observer): by timing condition, W, fleet
size, and K; hits at 96 (M >= 192) versus at floor(M/2) (M < 192); true-K and estimated-K ARI of hit runs against the other
runs of the same configurations.

(b) Extended range: for every E8 run that hit 96 with M >= 384, recompute the selection over {2, ..., min(floor(M/2), 768)}
on the same Ward tree and the same subsample; record the new K and its ARI. Also a fixed random sample of 200 runs with
M >= 384 that did not hit the cap (sampling seed 20261216, stratified by timing condition), to check whether extending the
range changes interior choices. M = 192 runs cannot be extended (96 = M/2) and are reported separately.

Interpretation rule: if the extended rule mostly moves above 96 and ARI falls, the cap limited over-splitting, and the
estimated-K ARIs reported in those cells are higher than an uncapped rule would give; if the new K stays at or near 96 with
similar ARI, the boundary is incidental; if ARI rises, the cap cost the estimating attacker, and the text says so.

## Output

Scripts `pilot/pilot2u_hdbscan_sensitivity.py` (Q1) and `pilot/pilot2v_silhouette_range.py` (Q2), results in
`pilot/results_countonly/`. Manuscript: the full configuration and rule in Section 5.2; the interpretation in Section 6.4;
the grids in a new supplementary table each. Replication package v1.2.0 adds the scripts, results, and this file.
