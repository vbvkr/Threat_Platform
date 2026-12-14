# Machine learning methodology

For readers who want to judge how the models were built and measured. The numbers come from [PHASE_2_RESULTS.md](PHASE_2_RESULTS.md), which is
generated from the database.

![From the dataset to the active model](diagrams/ml-pipeline.png)

## Data

CIC-IDS-Collection is the only training dataset: 9,167,581 flow records, 57 numeric features, 33 detailed labels in 8 classes. It has no addresses, ports or times.
Uploaded files are scored and never used for training. [DATASET_INVENTORY.md](DATASET_INVENTORY.md) lists rows per label.

## Preparation

1. 310 repeated rows and 14 rows with contradicting labels were removed.
2. Five columns that are exact copies of others were left out, which leaves 52 features.
3. Frequent labels were limited, so half of each part is benign and half is attacks. All classes stay present.
4. Each label was cut into contiguous blocks of at most 2,000 rows. A whole block goes to one part, so neighbouring and similar rows do not end up on both sides.

| Part | Rows | Used for |
| --- | --- | --- |
| Training | 419,807 | Fitting models, medians and scaling |
| Validation | 89,952 | All choices: settings, calibration, thresholds, active model |
| Test | 90,240 | One measurement per registered model; the database allows only one |

14.8% of the test rows nearly equal a training row (after rounding to three digits). For the active model, macro-F1 without these rows is the same: 0.9148.

## Training

- Settings were chosen in a pilot on 60,045 training rows, judged on validation rows. The final models use all training rows, seed 42.
- Rare classes get a higher weight (square root of the balanced weight).
- Temperature scaling of the probabilities is kept only if it lowers the calibration error on separate rows.
- Seven algorithms were compared, plus three ensembles. An ensemble is used only if it is better by a margin fixed in advance: at least 0.005
  macro-F1 at the lower end of the 95% interval. None reached it.

## Results on the test rows, eight classes

| Model | Accuracy | Macro-F1 | Benign rows flagged | Attacks found |
| --- | --- | --- | --- | --- |
| **LightGBM (active)** | 0.9597 | 0.9148 | 0.0470 | 0.9675 |
| Soft voting | 0.9638 | 0.9154 | 0.0363 | 0.9652 |
| Weighted voting | 0.9629 | 0.9139 | 0.0370 | 0.9642 |
| XGBoost | 0.9612 | 0.9116 | 0.0422 | 0.9662 |
| Random forest | 0.9626 | 0.9086 | 0.0338 | 0.9604 |
| Stacking | 0.9543 | 0.9051 | 0.0600 | 0.9720 |
| CatBoost | 0.9592 | 0.9011 | 0.0429 | 0.9639 |
| Extra trees | 0.9626 | 0.8994 | 0.0272 | 0.9544 |
| Neural network (MLP) | 0.9496 | 0.8635 | 0.0520 | 0.9547 |
| Logistic regression | 0.8894 | 0.7444 | 0.1083 | 0.9073 |

LightGBM is active because it was the best single model on the **validation** rows. Choosing by the test column would make that column worthless as a measurement.
The neural network and logistic regression stopped at their iteration limits, so their values may understate them.

### The active model per class

| Class | Test rows | Precision | Recall | F1 |
| --- | --- | --- | --- | --- |
| Benign | 45,005 | 0.9669 | 0.9530 | 0.9599 |
| Botnet | 2,849 | 0.9979 | 0.9996 | 0.9988 |
| Bruteforce | 3,618 | 0.9997 | 1.0000 | 0.9999 |
| DDoS | 25,522 | 0.9999 | 0.9979 | 0.9989 |
| DoS | 9,672 | 0.9956 | 0.9963 | 0.9959 |
| **Infiltration** | 2,790 | 0.3970 | 0.4867 | **0.4373** |
| Portscan | 336 | 0.8842 | 1.0000 | 0.9385 |
| Webattack | 448 | 0.9803 | 0.9978 | 0.9889 |

Infiltration looks like normal traffic in these features. It causes 2,063 of the 2,115 false alarms.

### Why accuracy is not enough

Half of the test rows are attacks. In the full collection, 78% of the rows are benign. At that balance, 85% of the rows that the active model flags are attacks, not
the higher share seen on the test rows. On a real network, where attacks are rarer still, false alarms would dominate more.

## Packet captures

Only 36 of the 52 features can be calculated from packets in a way that the dataset confirms. A separate model uses them: accuracy 0.9366 and macro-F1 0.8402.
The other 16 features are left out, because their original definition is unknown or their values are damaged in the dataset.
The flow builder follows the rules of CICFlowMeter. The original captures were not available, so extracted flows could not be compared with dataset rows.

## Anomaly detection

Isolation Forest, Local Outlier Factor and One-Class SVM learn benign training rows only. The limit of each is set so that 1% of benign validation rows exceed it.
At this strict limit, they find few attacks: the active detector for files finds 19% of the test attacks, the one for captures 12%. They add
observations and do not replace the classifier. Their score is not a probability.

## Explanations

SHAP and LIME show which inputs moved one prediction. Global SHAP and permutation importance describe the whole model. They explain the model, not the intent
of a person.

## What the results do not show

- Quality on networks other than the laboratory networks of the collection.
- Quality of the capture model on real traffic. No labelled capture is available.
- Protection against an attacker who adapts to the model.
