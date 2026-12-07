> Warning: ml/artifacts/thresholds.json is still a placeholder, so results at the validation cutoffs mean nothing
> Warning: `matcher` gives the same scores as `siglip_zeroshot`, so comparing them means nothing

24 test photos of 12 objects, 480 labeled candidates (0 without an image and 0 without a label left out). 0 photos have no identical or similar candidate, so they can't be ranked.

| Method | NDCG@3 [95%] | Hit@1 [95%] | P@3 identical [95%] |
|---|---|---|---|
| Lens order | 0.844 [0.754, 0.929] | 0.750 [0.542, 0.958] | 0.681 [0.514, 0.833] |
| ResNet-50 | 0.853 [0.760, 0.938] | 0.750 [0.542, 0.958] | 0.694 [0.528, 0.861] |
| SigLIP 2, zero-shot | 0.867 [0.799, 0.930] | 0.667 [0.458, 0.875] | 0.722 [0.583, 0.861] |
| Our matcher | 0.867 [0.799, 0.930] | 0.667 [0.458, 0.875] | 0.722 [0.583, 0.861] |

**Retrieval ceiling:** 100% of photos have an identical candidate [1.000, 1.000]; 100% have an identical or similar one [1.000, 1.000].

| Comparison | NDCG@3 difference [95%] | Result |
|---|---|---|
| Our matcher vs. Lens order | +0.023 [-0.031, +0.083] | no clear difference |
| Our matcher vs. SigLIP 2, zero-shot | +0.000 [+0.000, +0.000] | no clear difference |
| ResNet-50 vs. Lens order (secondary) | +0.008 [-0.054, +0.083] | no clear difference |
| SigLIP 2, zero-shot vs. Lens order (secondary) | +0.023 [-0.031, +0.083] | no clear difference |

| Labels from | similar / identical from | Macro-F1 | Identical: precision | Identical: recall |
|---|---|---|---|---|
| matcher, validation cutoffs | 0.600 / 0.800 | 0.263 | 0.588 | 0.968 |
| matcher, calibration cutoffs | 0.840 / 0.875 | 0.355 | 0.590 | 0.736 |
| siglip_zeroshot, calibration cutoffs | 0.840 / 0.875 | 0.355 | 0.590 | 0.736 |

| Group (descriptive only) | Photos | Lens order: NDCG@3 / Hit@1 | ResNet-50: NDCG@3 / Hit@1 | SigLIP 2, zero-shot: NDCG@3 / Hit@1 | Our matcher: NDCG@3 / Hit@1 |
|---|---|---|---|---|---|
| demo objects | 12 | 0.885 / 0.833 | 0.956 / 1.000 | 0.895 / 0.833 | 0.895 / 0.833 |
| other objects | 12 | 0.804 / 0.667 | 0.750 / 0.500 | 0.840 / 0.500 | 0.840 / 0.500 |
| clean photos | 12 | 0.809 / 0.750 | 0.850 / 0.833 | 0.897 / 0.750 | 0.897 / 0.750 |
| hard photos | 12 | 0.880 / 0.750 | 0.856 / 0.667 | 0.837 / 0.583 | 0.837 / 0.583 |
| Cell Phones and Accessories | 4 | 0.941 / 1.000 | 0.934 / 1.000 | 0.904 / 1.000 | 0.904 / 1.000 |
| Home and Kitchen | 6 | 0.809 / 0.833 | 0.769 / 0.500 | 0.914 / 0.667 | 0.914 / 0.667 |
| Office Products | 8 | 0.890 / 0.750 | 0.886 / 0.875 | 0.908 / 0.875 | 0.908 / 0.875 |
| Sports and Outdoors | 6 | 0.755 / 0.500 | 0.839 / 0.667 | 0.741 / 0.167 | 0.741 / 0.167 |
