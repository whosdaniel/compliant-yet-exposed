# Revision records

This folder documents the two revision rounds of the paper.

The three design files were written and frozen before the runs they govern:

- `prereg_E7_E8.md`: the design of E7 (unknown pool count) and E8 (fleet scale).
- `prereg_amendment1_count_only.md`: amendment 1, which moves the paper's results to the downlink observer (per-window record count).
- `prereg_amendment1a_scope.md`: amendment 1a, which adds the temporal-shuffle control to that re-run.

For the second round, `design_R2_posthoc.md` fixes the two post hoc checks that answer Reviewer 1's method questions (`pilot/pilot2u_hdbscan_sensitivity.py` and `pilot/pilot2v_silhouette_range.py`). It was frozen before either check ran. `pilot/pilot2w_r2_diagnostics.py` holds three later diagnostics that this design does not cover; the paper's supplementary material labels them as such. It does the same for the repeats with new seeds (`pilot/pilot2x_fresh_seeds.py`, `pilot/pilot2y_new_seeds.py`).

These files are working records written with AI assistance, as declared in the paper. They were not deposited in an external registry. They are published unchanged so that their SHA-256 hashes, listed in the paper's supplementary material and in `SHA256SUMS`, can be checked:

```
shasum -a 256 -c SHA256SUMS      # or: sha256sum -c SHA256SUMS
```

Paths inside these records name the development tree (`reference/revision_r1/`); in this package the records are in `revision/` and the code is in `pilot/`.

Also here:

- `amendment1_regression_report.json`: before the downlink re-run, the modified scripts reproduced every stored result field with the original features.
- `precision_regen_report.json`, `precision_regen_pilot2L_report.json`: the regeneration of the result files with six stored decimals; every new value lies inside the rounding interval of the stored one.
- `diagnostics/`: post hoc checks behind numbers in the paper and its supplementary material, each with its output.

Notes on single checks:

- The diagnostic behind amendment 1, `diagnostics/count_only_check.py`, re-scored 25 operating points with the record count alone and also computed the estimated-K ARI at 15 of them.
- The temporal-shuffle control of amendment 1a was compared with its stored file before its count-only run. The precision regeneration re-ran it with the original features and matched the stored file within rounding (`precision_regen_report.json`).
- One E8 configuration (adverse timing, 49,152 DERs, 64 pools, 96 windows) averages to a two-decimal tie at the five stored decimals. `diagnostics/e8_fullprecision_check.py` re-ran its five seeds at full precision, and Supplementary Table S3 uses that value.
- `pilot/pilot2u_hdbscan_sensitivity.py` and `pilot/pilot2w_r2_diagnostics.py` stop if they do not reproduce the stored values they start from, and `pilot/pilot2v_silhouette_range.py` reproduces the stored result of each of its 1,007 runs before it chooses again. `pilot/pilot2x_fresh_seeds.py` uses seeds 50 to 1549 after reproducing seeds 0 to 49.
- `pilot/pilot2y_new_seeds.py` with a seed shift of 0 reproduces every stored file of the fast experiments and the stored HDBSCAN check, and `pilot/pilot2s_verify.py` re-runs a fixed sample of the stored E8 runs.
