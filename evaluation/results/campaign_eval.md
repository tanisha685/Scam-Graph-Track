# ScamScope Campaign Recovery Evaluation (B-cubed)

## Summary Scores

| View | Indicators | B-cubed Precision | B-cubed Recall | B-cubed F1 |
| --- | ---: | ---: | ---: | ---: |
| (a) Campaign indicators only | 294 | 1.0000 | 1.0000 | 1.0000 |
| (b) All indicators (benign = singleton) | 478 | 1.0000 | 1.0000 | 1.0000 |

Detected clusters: **4** (Ground truth: **4**)

## Per-Campaign Recovery

### alpha (Traffic Fine Portal Cluster) -> C3
- Recovered: **73 / 73** (predicted cluster size: 73)
- Missed scam indicators: None
- Wrongly pulled in: None

### beta (Parcel Customs Fee Cluster) -> C1
- Recovered: **74 / 74** (predicted cluster size: 74)
- Missed scam indicators: None
- Wrongly pulled in: None

### gamma (Account Verification Portal Cluster) -> C4
- Recovered: **73 / 73** (predicted cluster size: 73)
- Missed scam indicators: None
- Wrongly pulled in: None

### delta (Remote Task Payout Cluster) -> C2
- Recovered: **74 / 74** (predicted cluster size: 74)
- Missed scam indicators: None
- Wrongly pulled in: None

## Extra (Non-Campaign) Predicted Clusters

None.
