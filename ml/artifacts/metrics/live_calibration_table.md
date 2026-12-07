> Warning: ml/artifacts/thresholds.json is still a placeholder, so results at the validation cutoffs mean nothing
> Warning: `matcher` gives the same scores as `siglip_zeroshot`, so comparing them means nothing

10 calibration photos of 5 objects, 200 labeled candidates (0 without an image and 0 without a label left out). 0 photos have no identical or similar candidate, so they can't be ranked.

| Method | NDCG@3 [95%] | Hit@1 [95%] | P@3 identical [95%] |
|---|---|---|---|
| Lens order | 0.842 [0.698, 0.985] | 0.900 [0.700, 1.000] | 0.667 [0.367, 0.967] |
| ResNet-50 | 0.803 [0.603, 1.000] | 0.600 [0.200, 1.000] | 0.633 [0.233, 1.000] |
| SigLIP 2, zero-shot | 0.828 [0.666, 0.988] | 0.600 [0.200, 1.000] | 0.633 [0.267, 0.967] |
| Our matcher | 0.828 [0.666, 0.988] | 0.600 [0.200, 1.000] | 0.633 [0.267, 0.967] |

**Retrieval ceiling:** 100% of photos have an identical candidate [1.000, 1.000]; 100% have an identical or similar one [1.000, 1.000].

| Comparison | NDCG@3 difference [95%] | Result |
|---|---|---|
| Our matcher vs. Lens order | -0.013 [-0.068, +0.036] | no clear difference |
| Our matcher vs. SigLIP 2, zero-shot | +0.000 [+0.000, +0.000] | no clear difference |
| ResNet-50 vs. Lens order (secondary) | -0.039 [-0.114, +0.030] | no clear difference |
| SigLIP 2, zero-shot vs. Lens order (secondary) | -0.013 [-0.068, +0.036] | no clear difference |

| Labels from | similar / identical from | Macro-F1 | Identical: precision | Identical: recall |
|---|---|---|---|---|
| matcher, calibration cutoffs | 0.840 / 0.875 | 0.367 | 0.582 | 0.873 |
| siglip_zeroshot, calibration cutoffs | 0.840 / 0.875 | 0.367 | 0.582 | 0.873 |

| Group (descriptive only) | Photos | Lens order: NDCG@3 / Hit@1 | ResNet-50: NDCG@3 / Hit@1 | SigLIP 2, zero-shot: NDCG@3 / Hit@1 | Our matcher: NDCG@3 / Hit@1 |
|---|---|---|---|---|---|
| demo objects | 0 | – | – | – | – |
| other objects | 10 | 0.842 / 0.900 | 0.803 / 0.600 | 0.828 / 0.600 | 0.828 / 0.600 |
| clean photos | 5 | 0.833 / 0.800 | 0.843 / 0.600 | 0.866 / 0.600 | 0.866 / 0.600 |
| hard photos | 5 | 0.850 / 1.000 | 0.763 / 0.600 | 0.790 / 0.600 | 0.790 / 0.600 |
| Cell Phones and Accessories | 2 | 0.617 / 0.500 | 0.515 / 0.000 | 0.633 / 0.000 | 0.633 / 0.000 |
| Home and Kitchen | 4 | 0.795 / 1.000 | 0.750 / 0.500 | 0.783 / 0.500 | 0.783 / 0.500 |
| Office Products | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Sports and Outdoors | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 0.941 / 1.000 | 0.941 / 1.000 |
