Per-labeler sensitivity check (calibration), pre-registered 2026-12-06. Labeler of a photo = who labeled most of its candidates.

**labeled by B** (5 photos, 5 objects)

| Method | NDCG@3 [95%] | Hit@1 [95%] | NDCG@3 vs lens | Hit@1 vs lens |
|---|---|---|---|---|
| lens | 0.880 [0.746, 1.000] | 1.000 [1.000, 1.000] | (baseline) | (baseline) |
| resnet50 | 0.763 [0.516, 1.000] | 0.600 [0.200, 1.000] | -0.117 [-0.257, +0.000] no clear difference | -0.400 [-0.800, +0.000] no clear difference |
| siglip_zeroshot | 0.790 [0.603, 0.977] | 0.600 [0.200, 1.000] | -0.090 [-0.164, -0.020] worse | -0.400 [-0.800, +0.000] no clear difference |
| matcher | 0.790 [0.603, 0.977] | 0.600 [0.200, 1.000] | -0.090 [-0.164, -0.020] worse | -0.400 [-0.800, +0.000] no clear difference |

**labeled by A** (5 photos, 5 objects)

| Method | NDCG@3 [95%] | Hit@1 [95%] | NDCG@3 vs lens | Hit@1 vs lens |
|---|---|---|---|---|
| lens | 0.803 [0.633, 0.970] | 0.800 [0.400, 1.000] | (baseline) | (baseline) |
| resnet50 | 0.843 [0.669, 1.000] | 0.600 [0.200, 1.000] | +0.040 [-0.039, +0.118] no clear difference | -0.200 [-0.600, +0.000] no clear difference |
| siglip_zeroshot | 0.866 [0.693, 1.000] | 0.600 [0.200, 1.000] | +0.063 [-0.039, +0.172] no clear difference | -0.200 [-0.600, +0.000] no clear difference |
| matcher | 0.866 [0.693, 1.000] | 0.600 [0.200, 1.000] | +0.063 [-0.039, +0.172] no clear difference | -0.200 [-0.600, +0.000] no clear difference |

