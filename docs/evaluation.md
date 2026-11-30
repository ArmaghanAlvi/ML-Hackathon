# Evaluation

## Offline (Stream A)
TBD: Recall@1/@5 on test for ResNet-50, zero-shot SigLIP 2, trained head; PR curve, ROC-AUC.

## Real-photo / live (Stream B)
TBD: NDCG@3 (primary; identical = 2, similar = 1), Hit@1 and Precision@3 for identical, each with 95% bootstrap intervals over test objects; 3-class confusion matrix at validation and calibration cutoffs; retrieval ceiling; comparison table (Lens order vs. ResNet vs. zero-shot SigLIP vs. ours); labeler agreement (Cohen's kappa, unweighted and linear-weighted).

## Review model (Stream B)
TBD: TF-IDF + LR baseline vs. DistilBERT; macro-F1, PR-AUC, confusion matrix.

## Re-ranker (Stream A)
TBD: grouped CV, NDCG@3 and precision@3 vs. Lens order and matcher alone.

## Error analysis
TBD: 5–10 categorized failures.

## Limitations
TBD
