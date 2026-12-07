Per-labeler sensitivity check (test), pre-registered 2026-12-06. Labeler of a photo = who labeled most of its candidates.

**labeled by B** (12 photos, 9 objects)

| Method | NDCG@3 [95%] | Hit@1 [95%] | NDCG@3 vs lens | Hit@1 vs lens |
|---|---|---|---|---|
| lens | 0.785 [0.618, 0.903] | 0.667 [0.300, 0.929] | (baseline) | (baseline) |
| resnet50 | 0.843 [0.722, 0.927] | 0.833 [0.556, 1.000] | +0.059 [+0.000, +0.138] no clear difference | +0.167 [+0.000, +0.445] no clear difference |
| siglip_zeroshot | 0.861 [0.759, 0.932] | 0.667 [0.364, 0.917] | +0.076 [-0.004, +0.198] no clear difference | +0.000 [-0.214, +0.231] no clear difference |
| matcher | 0.861 [0.759, 0.932] | 0.667 [0.364, 0.917] | +0.076 [-0.004, +0.198] no clear difference | +0.000 [-0.214, +0.231] no clear difference |

**labeled by A** (12 photos, 9 objects)

| Method | NDCG@3 [95%] | Hit@1 [95%] | NDCG@3 vs lens | Hit@1 vs lens |
|---|---|---|---|---|
| lens | 0.904 [0.803, 0.973] | 0.833 [0.600, 1.000] | (baseline) | (baseline) |
| resnet50 | 0.863 [0.735, 0.943] | 0.667 [0.300, 0.876] | -0.042 [-0.156, +0.071] no clear difference | -0.167 [-0.545, +0.154] no clear difference |
| siglip_zeroshot | 0.874 [0.787, 0.944] | 0.667 [0.300, 0.923] | -0.031 [-0.104, +0.040] no clear difference | -0.167 [-0.556, +0.143] no clear difference |
| matcher | 0.874 [0.787, 0.944] | 0.667 [0.300, 0.923] | -0.031 [-0.104, +0.040] no clear difference | -0.167 [-0.556, +0.143] no clear difference |

