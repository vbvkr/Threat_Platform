# Phase 2 measured results

Generated from the database by `python -m app.report` on 2026-12-14 06:42 UTC. Do not edit by hand.

Split `bc3030eb-ce91-403d-b71a-411db80873b5`: 419,807 training, 89,952 validation and 90,240 test rows. Choices were made on validation rows. Each model was scored on the test rows once.

## Active models

| Slot | Model | Id |
| --- | --- | --- |
| flow-classifier | lightgbm-class-full v1 | 6ee4b4fc-dbaa-461b-bfaf-9db208d52309 |
| capture-classifier | lightgbm-class-capture v1 | 876875b9-3a84-49c3-ad45-cb0d755398dc |
| flow-anomaly | local-outlier-factor-full v1 | 6e08a624-da89-46ee-b10e-2375b344c4d4 |
| capture-anomaly | isolation-forest-capture v1 | 89579637-0d44-4028-808b-7983a58198b9 |

## Eight classes, all features

| Model | Val. macro-F1 | Test macro-F1 | Test accuracy | Test weighted-F1 | Test PR-AUC | Benign FPR | Attack detection | Macro-F1, novel rows | Attack precision, natural balance | ECE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| weighted-voting-class-full v1 | 0.8930 | 0.9139 | 0.9629 | 0.9631 | 0.9263 | 0.0370 | 0.9642 | 0.9136 | 0.8790 | 0.0185 |
| soft-voting-class-full v1 | 0.8917 | 0.9154 | 0.9638 | 0.9639 | 0.9276 | 0.0363 | 0.9652 | 0.9150 | 0.8812 | 0.0213 |
| lightgbm-class-full v1 | 0.8901 | 0.9148 | 0.9597 | 0.9615 | 0.9256 | 0.0470 | 0.9675 | 0.9148 | 0.8516 | 0.0191 |
| xgboost-class-full v1 | 0.8885 | 0.9116 | 0.9612 | 0.9622 | 0.9258 | 0.0422 | 0.9662 | 0.9115 | 0.8647 | 0.0204 |
| stacking-class-full v1 | 0.8835 | 0.9051 | 0.9543 | 0.9582 | 0.9252 | 0.0600 | 0.9720 | 0.9050 | 0.8184 | 0.0247 |
| random-forest-class-full v1 | 0.8807 | 0.9086 | 0.9626 | 0.9618 | 0.9222 | 0.0338 | 0.9604 | 0.9084 | 0.8880 | 0.0110 |
| catboost-class-full v1 | 0.8749 | 0.9011 | 0.9592 | 0.9598 | 0.9224 | 0.0429 | 0.9639 | 0.9005 | 0.8624 | 0.0169 |
| extra-trees-class-full v1 | 0.8703 | 0.8994 | 0.9626 | 0.9601 | 0.9217 | 0.0272 | 0.9544 | 0.8982 | 0.9078 | 0.0163 |
| mlp-class-full v1 | 0.8381 | 0.8635 | 0.9496 | 0.9497 | 0.9088 | 0.0520 | 0.9547 | 0.8629 | 0.8369 | 0.0334 |
| logistic-regression-class-full v1 | 0.7000 | 0.7444 | 0.8894 | 0.8830 | 0.7873 | 0.1083 | 0.9073 | 0.7425 | 0.6965 | 0.0485 |

| Model | Fit s | Peak MB | One row ms | Rows/s | Artifact MB | Optimiser |
| --- | --- | --- | --- | --- | --- | --- |
| weighted-voting-class-full v1 | 15.6700 | 900 | 45.8670 | 21882 | 51.3930 |  |
| soft-voting-class-full v1 | 13.1700 | 871 | 45.5510 | 22058 | 51.3880 |  |
| lightgbm-class-full v1 | 36.5400 | 1118 | 6.6730 | 34454 | 3.6490 |  |
| xgboost-class-full v1 | 49.2600 | 1207 | 6.5750 | 105486 | 2.4120 |  |
| stacking-class-full v1 | 381.8800 | 2317 | 44.9880 | 21418 | 51.3900 |  |
| random-forest-class-full v1 | 64.3100 | 1331 | 29.2010 | 164732 | 45.3100 |  |
| catboost-class-full v1 | 200.0600 | 1235 | 5.3060 | 504661 | 2.4490 |  |
| extra-trees-class-full v1 | 53.5800 | 1281 | 29.0780 | 161198 | 62.2150 |  |
| mlp-class-full v1 | 280.0500 | 1495 | 5.2950 | 258354 | 0.6860 | limit reached |
| logistic-regression-class-full v1 | 23.2800 | 1594 | 5.2180 | 406787 | 0.0060 | limit reached |

## Benign or attack, all features

| Model | Val. macro-F1 | Test macro-F1 | Test accuracy | Test weighted-F1 | Test PR-AUC | Benign FPR | Attack detection | Macro-F1, novel rows | Attack precision, natural balance | ECE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catboost-binary-full v1 | 0.9653 | 0.9694 | 0.9694 | 0.9694 | 0.9938 | 0.0062 | 0.9451 | 0.9653 | 0.9772 | 0.0064 |
| xgboost-binary-full v1 | 0.9650 | 0.9695 | 0.9696 | 0.9695 | 0.9939 | 0.0054 | 0.9446 | 0.9655 | 0.9801 | 0.0064 |
| lightgbm-binary-full v1 | 0.9649 | 0.9698 | 0.9698 | 0.9698 | 0.9940 | 0.0054 | 0.9452 | 0.9658 | 0.9802 | 0.0064 |
| random-forest-binary-full v1 | 0.9638 | 0.9690 | 0.9690 | 0.9690 | 0.9935 | 0.0093 | 0.9474 | 0.9651 | 0.9661 | 0.0059 |
| extra-trees-binary-full v1 | 0.9625 | 0.9681 | 0.9681 | 0.9681 | 0.9929 | 0.0061 | 0.9425 | 0.9638 | 0.9774 | 0.0071 |
| mlp-binary-full v1 | 0.9621 | 0.9661 | 0.9661 | 0.9661 | 0.9901 | 0.0108 | 0.9431 | 0.9615 | 0.9609 | 0.0066 |
| logistic-regression-binary-full v1 | 0.8419 | 0.8439 | 0.8439 | 0.8439 | 0.9149 | 0.1659 | 0.8537 | 0.8473 | 0.5907 | 0.0446 |

| Model | Fit s | Peak MB | One row ms | Rows/s | Artifact MB | Optimiser |
| --- | --- | --- | --- | --- | --- | --- |
| catboost-binary-full v1 | 14.6300 | 1010 | 5.2930 | 516775 | 0.4850 |  |
| xgboost-binary-full v1 | 6.7900 | 1177 | 6.0070 | 346675 | 0.4030 |  |
| lightgbm-binary-full v1 | 6.0000 | 1124 | 6.3150 | 250897 | 0.4630 |  |
| random-forest-binary-full v1 | 66.9600 | 1214 | 29.1180 | 163235 | 33.9380 |  |
| extra-trees-binary-full v1 | 51.0600 | 1164 | 29.0500 | 165956 | 43.3110 |  |
| mlp-binary-full v1 | 248.6600 | 1493 | 4.9960 | 144074 | 0.6760 | limit reached |
| logistic-regression-binary-full v1 | 9.9400 | 1596 | 5.3750 | 431085 | 0.0040 | limit reached |

## 33 detailed labels, all features

| Model | Val. macro-F1 | Test macro-F1 | Test accuracy | Test weighted-F1 | Test PR-AUC | Benign FPR | Attack detection | Macro-F1, novel rows | Attack precision, natural balance | ECE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lightgbm-label-full v1 | 0.8818 | 0.8918 | 0.9473 | 0.9494 | 0.9106 | 0.0491 | 0.9680 | 0.8935 | 0.8460 | 0.0156 |

| Model | Fit s | Peak MB | One row ms | Rows/s | Artifact MB | Optimiser |
| --- | --- | --- | --- | --- | --- | --- |
| lightgbm-label-full v1 | 134.0500 | 1293 | 7.7850 | 5261 | 13.5670 |  |

## Eight classes, capture-compatible features

| Model | Val. macro-F1 | Test macro-F1 | Test accuracy | Test weighted-F1 | Test PR-AUC | Benign FPR | Attack detection | Macro-F1, novel rows | Attack precision, natural balance | ECE |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lightgbm-class-capture v1 | 0.8248 | 0.8402 | 0.9366 | 0.9384 | 0.8957 | 0.0631 | 0.9576 | 0.8425 | 0.8085 | 0.0214 |
| xgboost-class-capture v1 | 0.8229 | 0.8418 | 0.9377 | 0.9387 | 0.8950 | 0.0587 | 0.9561 | 0.8443 | 0.8189 | 0.0214 |
| random-forest-class-capture v1 | 0.8172 | 0.8455 | 0.9413 | 0.9410 | 0.8898 | 0.0521 | 0.9538 | 0.8467 | 0.8357 | 0.0174 |

| Model | Fit s | Peak MB | One row ms | Rows/s | Artifact MB | Optimiser |
| --- | --- | --- | --- | --- | --- | --- |
| lightgbm-class-capture v1 | 29.4200 | 894 | 5.0890 | 34245 | 3.6540 |  |
| xgboost-class-capture v1 | 41.6300 | 991 | 4.8620 | 109808 | 2.6280 |  |
| random-forest-class-capture v1 | 51.3700 | 1248 | 27.7520 | 146074 | 64.5590 |  |

## Test results per class: lightgbm-class-full v1 (flow-classifier)

| Class | Support | Precision | Recall | F1 | FPR |
| --- | --- | --- | --- | --- | --- |
| Benign | 45005 | 0.9669 | 0.9530 | 0.9599 | 0.0325 |
| Botnet | 2849 | 0.9979 | 0.9996 | 0.9988 | 0.0001 |
| Bruteforce | 3618 | 0.9997 | 1.0000 | 0.9999 | 0.0000 |
| DDoS | 25522 | 0.9999 | 0.9979 | 0.9989 | 0.0000 |
| DoS | 9672 | 0.9956 | 0.9963 | 0.9959 | 0.0005 |
| Infiltration | 2790 | 0.3970 | 0.4867 | 0.4373 | 0.0236 |
| Portscan | 336 | 0.8842 | 1.0000 | 0.9385 | 0.0005 |
| Webattack | 448 | 0.9803 | 0.9978 | 0.9889 | 0.0001 |

Confusion matrix (rows are true classes):

| True class | Benign | Botnet | Bruteforce | DDoS | DoS | Infiltration | Portscan | Webattack |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Benign | 42890 | 5 | 1 | 3 | 38 | 2063 | 0 | 5 |
| Botnet | 1 | 2848 | 0 | 0 | 0 | 0 | 0 | 0 |
| Bruteforce | 0 | 0 | 3618 | 0 | 0 | 0 | 0 | 0 |
| DDoS | 5 | 0 | 0 | 25468 | 5 | 0 | 44 | 0 |
| DoS | 33 | 0 | 0 | 0 | 9636 | 0 | 0 | 3 |
| Infiltration | 1430 | 1 | 0 | 0 | 0 | 1358 | 0 | 1 |
| Portscan | 0 | 0 | 0 | 0 | 0 | 0 | 336 | 0 |
| Webattack | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 447 |

Per detailed label:

| Label | Support | Correct class | Flagged as attack | Reliable |
| --- | --- | --- | --- | --- |
| Benign | 45005 | 0.9530 | 0.0470 | yes |
| Botnet | 2849 | 0.9996 | 0.9996 | yes |
| Bruteforce-FTP | 897 | 1.0000 | 1.0000 | yes |
| Bruteforce-SSH | 2721 | 1.0000 | 1.0000 | yes |
| DDoS | 2952 | 0.9997 | 0.9997 | yes |
| DDoS-DNS | 549 | 0.9945 | 1.0000 | yes |
| DDoS-Ddossim | 765 | 1.0000 | 1.0000 | yes |
| DDoS-HOIC | 2852 | 1.0000 | 1.0000 | yes |
| DDoS-LDAP | 312 | 1.0000 | 1.0000 | yes |
| DDoS-LOIC-HTTP | 2825 | 0.9996 | 0.9996 | yes |
| DDoS-MSSQL | 1767 | 0.9983 | 0.9994 | yes |
| DDoS-NTP | 2804 | 0.9996 | 1.0000 | yes |
| DDoS-NetBIOS | 99 | 0.7071 | 1.0000 | yes |
| DDoS-SNMP | 217 | 1.0000 | 1.0000 | yes |
| DDoS-Slowloris | 276 | 0.9819 | 1.0000 | yes |
| DDoS-Syn | 3166 | 0.9968 | 0.9994 | yes |
| DDoS-TFTP | 2837 | 1.0000 | 1.0000 | yes |
| DDoS-UDP | 2835 | 0.9996 | 1.0000 | yes |
| DDoS-UDPLag | 1266 | 1.0000 | 1.0000 | yes |
| DoS-Goldeneye | 2890 | 1.0000 | 1.0000 | yes |
| DoS-Heartbleed | 2 | 1.0000 | 1.0000 | no (fewer than 30 rows) |
| DoS-Hulk | 2847 | 1.0000 | 1.0000 | yes |
| DoS-Rudy | 102 | 1.0000 | 1.0000 | yes |
| DoS-Slowbody | 93 | 0.9032 | 0.9032 | yes |
| DoS-Slowheaders | 246 | 1.0000 | 1.0000 | yes |
| DoS-Slowhttptest | 789 | 1.0000 | 1.0000 | yes |
| DoS-Slowloris | 2286 | 0.9930 | 0.9943 | yes |
| DoS-Slowread | 417 | 0.9736 | 0.9736 | yes |
| Infiltration | 2790 | 0.4867 | 0.4875 | yes |
| Portscan | 336 | 1.0000 | 1.0000 | yes |
| Webattack-SQLi | 16 | 0.9375 | 0.9375 | no (fewer than 30 rows) |
| Webattack-XSS | 129 | 1.0000 | 1.0000 | yes |
| Webattack-bruteforce | 303 | 1.0000 | 1.0000 | yes |

## Test results per class: lightgbm-class-capture v1 (capture-classifier)

| Class | Support | Precision | Recall | F1 | FPR |
| --- | --- | --- | --- | --- | --- |
| Benign | 45005 | 0.9565 | 0.9369 | 0.9466 | 0.0424 |
| Botnet | 2849 | 0.9810 | 0.9972 | 0.9890 | 0.0006 |
| Bruteforce | 3618 | 0.9994 | 0.9994 | 0.9994 | 0.0000 |
| DDoS | 25522 | 0.9672 | 0.9821 | 0.9746 | 0.0131 |
| DoS | 9672 | 0.9512 | 0.9152 | 0.9329 | 0.0056 |
| Infiltration | 2790 | 0.3878 | 0.4577 | 0.4199 | 0.0231 |
| Portscan | 336 | 0.5213 | 0.8363 | 0.6423 | 0.0029 |
| Webattack | 448 | 0.7194 | 0.9442 | 0.8166 | 0.0018 |

Confusion matrix (rows are true classes):

| True class | Benign | Botnet | Bruteforce | DDoS | DoS | Infiltration | Portscan | Webattack |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Benign | 42167 | 39 | 2 | 297 | 175 | 2010 | 181 | 134 |
| Botnet | 4 | 2841 | 0 | 0 | 0 | 0 | 0 | 4 |
| Bruteforce | 1 | 0 | 3616 | 0 | 0 | 0 | 0 | 1 |
| DDoS | 129 | 3 | 0 | 25064 | 250 | 1 | 66 | 9 |
| DoS | 257 | 10 | 0 | 541 | 8852 | 5 | 0 | 7 |
| Infiltration | 1464 | 3 | 0 | 11 | 16 | 1277 | 9 | 10 |
| Portscan | 42 | 0 | 0 | 0 | 13 | 0 | 281 | 0 |
| Webattack | 23 | 0 | 0 | 0 | 0 | 0 | 2 | 423 |

Per detailed label:

| Label | Support | Correct class | Flagged as attack | Reliable |
| --- | --- | --- | --- | --- |
| Benign | 45005 | 0.9369 | 0.0631 | yes |
| Botnet | 2849 | 0.9972 | 0.9986 | yes |
| Bruteforce-FTP | 897 | 1.0000 | 1.0000 | yes |
| Bruteforce-SSH | 2721 | 0.9993 | 0.9996 | yes |
| DDoS | 2952 | 0.9973 | 0.9973 | yes |
| DDoS-DNS | 549 | 0.9945 | 0.9982 | yes |
| DDoS-Ddossim | 765 | 0.9699 | 0.9791 | yes |
| DDoS-HOIC | 2852 | 0.9569 | 0.9828 | yes |
| DDoS-LDAP | 312 | 1.0000 | 1.0000 | yes |
| DDoS-LOIC-HTTP | 2825 | 0.9239 | 0.9848 | yes |
| DDoS-MSSQL | 1767 | 0.9977 | 0.9994 | yes |
| DDoS-NTP | 2804 | 0.9993 | 1.0000 | yes |
| DDoS-NetBIOS | 99 | 0.6162 | 1.0000 | yes |
| DDoS-SNMP | 217 | 1.0000 | 1.0000 | yes |
| DDoS-Slowloris | 276 | 0.9891 | 1.0000 | yes |
| DDoS-Syn | 3166 | 0.9924 | 0.9984 | yes |
| DDoS-TFTP | 2837 | 0.9996 | 1.0000 | yes |
| DDoS-UDP | 2835 | 0.9989 | 0.9996 | yes |
| DDoS-UDPLag | 1266 | 0.9913 | 0.9961 | yes |
| DoS-Goldeneye | 2890 | 0.9381 | 0.9979 | yes |
| DoS-Heartbleed | 2 | 1.0000 | 1.0000 | no (fewer than 30 rows) |
| DoS-Hulk | 2847 | 0.8486 | 0.9687 | yes |
| DoS-Rudy | 102 | 1.0000 | 1.0000 | yes |
| DoS-Slowbody | 93 | 0.8710 | 0.9355 | yes |
| DoS-Slowheaders | 246 | 0.9512 | 0.9756 | yes |
| DoS-Slowhttptest | 789 | 1.0000 | 1.0000 | yes |
| DoS-Slowloris | 2286 | 0.9256 | 0.9401 | yes |
| DoS-Slowread | 417 | 0.9616 | 0.9688 | yes |
| Infiltration | 2790 | 0.4577 | 0.4753 | yes |
| Portscan | 336 | 0.8363 | 0.8750 | yes |
| Webattack-SQLi | 16 | 0.8125 | 0.8125 | no (fewer than 30 rows) |
| Webattack-XSS | 129 | 0.9845 | 0.9845 | yes |
| Webattack-bruteforce | 303 | 0.9340 | 0.9406 | yes |

## Anomaly detectors

| Detector | Benign reference rows | Threshold | Val. ROC-AUC | Test ROC-AUC | Test benign FPR | Test attack detection | Rows/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| isolation-forest-full v1 | 50000 | 0.6183 | 0.8466 | 0.8457 | 0.0089 | 0.0321 | 84075 |
| local-outlier-factor-full v1 | 10000 | 4.8352 | 0.8693 | 0.8714 | 0.0112 | 0.1932 | 75558 |
| one-class-svm-full v1 | 5000 | -2.6811 | 0.6940 | 0.6957 | 0.0096 | 0.2556 | 134517 |
| isolation-forest-capture v1 | 50000 | 0.6215 | 0.8759 | 0.8797 | 0.0083 | 0.1178 | 89361 |
| local-outlier-factor-capture v1 | 10000 | 4.9151 | 0.8265 | 0.8179 | 0.0094 | 0.1651 | 87099 |
| one-class-svm-capture v1 | 5000 | -4.4711 | 0.6959 | 0.6947 | 0.0094 | 0.3082 | 182732 |

## Ensembles against their best member (validation rows)

| Ensemble | Best member | Macro-F1 difference | 95% interval |
| --- | --- | --- | --- |
| soft-voting-class-full v1 | lightgbm-class-full v1 | 0.0015 | [-0.001368, 0.004595] |
| weighted-voting-class-full v1 | lightgbm-class-full v1 | 0.0002 | [-0.001984, 0.002362] |
| stacking-class-full v1 | lightgbm-class-full v1 | -0.0067 | [-0.009364, -0.00321] |

## Pilot settings (validation rows, subset of the training part)

| Algorithm | Rows | Settings | Transform | Weights | Macro-F1 | Benign FPR |
| --- | --- | --- | --- | --- | --- | --- |
| xgboost | 60045 | device=cpu, max_bin=256, max_depth=8, subsample=0.8, reg_lambda=1.0, n_estimators=300, learning_rate=0.1, colsample_bytree=0.8, min_child_weight=1.0 | standard | sqrt_balanced | 0.8586 | 0.0328 |
| xgboost | 60045 | device=cpu, max_bin=256, max_depth=6, subsample=0.8, reg_lambda=1.0, n_estimators=300, learning_rate=0.1, colsample_bytree=0.8, min_child_weight=1.0 | standard | sqrt_balanced | 0.8638 | 0.0342 |
| xgboost | 60045 | device=cpu, max_bin=256, max_depth=10, subsample=0.8, reg_lambda=1.0, n_estimators=300, learning_rate=0.1, colsample_bytree=0.8, min_child_weight=3.0 | standard | sqrt_balanced | 0.8594 | 0.0343 |
| lightgbm | 60045 | subsample=0.8, num_leaves=63, reg_lambda=1.0, n_estimators=300, learning_rate=0.05, colsample_bytree=0.8, min_child_samples=20 | standard | sqrt_balanced | 0.8707 | 0.0356 |
| lightgbm | 60045 | subsample=0.8, num_leaves=31, reg_lambda=1.0, n_estimators=300, learning_rate=0.1, colsample_bytree=0.8, min_child_samples=20 | standard | sqrt_balanced | 0.8713 | 0.0380 |
| lightgbm | 60045 | subsample=0.8, num_leaves=127, reg_lambda=1.0, n_estimators=300, learning_rate=0.05, colsample_bytree=0.8, min_child_samples=40 | standard | sqrt_balanced | 0.8704 | 0.0338 |
| catboost | 60045 | depth=8, device=cpu, iterations=300, l2_leaf_reg=3.0, learning_rate=0.15 | standard | sqrt_balanced | 0.8538 | 0.0397 |
| catboost | 60045 | depth=6, device=cpu, iterations=400, l2_leaf_reg=3.0, learning_rate=0.15 | standard | sqrt_balanced | 0.8518 | 0.0381 |
| random_forest | 60045 | max_depth=25, max_features=0.2, n_estimators=150, min_samples_leaf=3 | standard | sqrt_balanced | 0.8566 | 0.0363 |
| random_forest | 60045 | max_depth=25, max_features=0.3, n_estimators=150, min_samples_leaf=1 | standard | sqrt_balanced | 0.8619 | 0.0343 |
| random_forest | 60045 | max_depth=25, max_features=0.4, n_estimators=150, min_samples_leaf=3 | standard | sqrt_balanced | 0.8610 | 0.0370 |
| extra_trees | 60045 | max_depth=25, max_features=0.2, n_estimators=150, min_samples_leaf=3 | standard | sqrt_balanced | 0.8381 | 0.0257 |
| extra_trees | 60045 | max_depth=25, max_features=0.4, n_estimators=150, min_samples_leaf=1 | standard | sqrt_balanced | 0.8541 | 0.0182 |
| extra_trees | 60045 | max_depth=25, max_features=0.6, n_estimators=150, min_samples_leaf=3 | standard | sqrt_balanced | 0.8551 | 0.0270 |
| logistic_regression | 60045 | C=1.0, max_iter=300 | log_standard | sqrt_balanced | 0.6828 | 0.1205 |
| logistic_regression | 60045 | C=10.0, max_iter=300 | log_standard | sqrt_balanced | 0.6801 | 0.1226 |
| logistic_regression | 60045 | C=1.0, max_iter=300 | standard | sqrt_balanced | 0.6500 | 0.0850 |
| mlp | 60045 | alpha=0.0001, epochs=30, batch_size=512, hidden_layers=[128, 64], learning_rate=0.001 | log_standard | sqrt_balanced | 0.7888 | 0.1992 |
| mlp | 60045 | alpha=0.001, epochs=30, batch_size=512, hidden_layers=[256, 128], learning_rate=0.001 | log_standard | sqrt_balanced | 0.8148 | 0.0371 |
| mlp | 60045 | alpha=0.0001, epochs=30, batch_size=512, hidden_layers=[128, 64], learning_rate=0.001 | log_standard | none | 0.7980 | 0.0160 |

## Packet capture feature compatibility

Agreement is measured on the training rows of the split.

| Feature | Status | Used | Unit | Direction | Definition | Identity tested | Agreement | Note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Flow Duration | confirmed | yes | microseconds | both directions | last minus first packet time | Duration = 2 x Flow IAT Mean for three packets | 100.00% of 21,141 |  |
| Total Fwd Packets | confirmed | yes | packets | forward | packet count | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Total Backward Packets | confirmed | yes | packets | backward | packet count | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Fwd Packets Length Total | confirmed | yes | bytes | forward | sum of transport payload | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Bwd Packets Length Total | confirmed | yes | bytes | backward | sum of transport payload | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Fwd Packet Length Max | confirmed | yes | bytes | forward | largest transport payload | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Fwd Packet Length Mean | confirmed | yes | bytes | forward | total payload / packets | Total / packets | 100.00% of 418,184 |  |
| Fwd Packet Length Std | confirmed | yes | bytes | forward | sample standard deviation (n-1) of payload sizes | \|2 Max - Total\| / sqrt 2 for two packets | 100.00% of 93,089 |  |
| Bwd Packet Length Max | confirmed | yes | bytes | backward | largest transport payload | A count, sum or maximum used as an operand in the identities of other confirmed features | n/a |  |
| Bwd Packet Length Mean | confirmed | yes | bytes | backward | total payload / packets | Total / packets | 100.00% of 302,380 |  |
| Bwd Packet Length Std | confirmed | yes | bytes | backward | sample standard deviation (n-1) of payload sizes | \|2 Max - Total\| / sqrt 2 for two packets | 100.00% of 54,742 |  |
| Flow Bytes/s | confirmed | yes | bytes/second | both directions | payload of both directions / duration | payload / duration | 99.98% of 419,807 |  |
| Flow Packets/s | confirmed | yes | packets/second | both directions | packets of both directions / duration | packets / duration | 100.00% of 419,807 |  |
| Flow IAT Mean | confirmed | yes | microseconds | both directions | mean gap between consecutive packets; 0 without gaps | duration / (packets - 1) | 100.00% of 419,807 |  |
| Flow IAT Std | confirmed | yes | microseconds | both directions | sample standard deviation (n-1) of gaps | (Max - Min) / sqrt 2 for three packets, within 1% of the largest term | 100.00% of 21,138 |  |
| Flow IAT Max | confirmed | yes | microseconds | both directions | largest gap | Max + Min = duration for three packets, within 1% of the largest term | 100.00% of 21,138 |  |
| Flow IAT Min | confirmed | yes | microseconds | both directions | smallest gap | Max + Min = duration for three packets, within 1% of the largest term | 100.00% of 21,138 |  |
| Fwd IAT Total | confirmed | yes | microseconds | forward | last minus first packet time in this direction | Max + Min for three packets, within 1% of the largest term | 100.00% of 66,841 |  |
| Fwd IAT Mean | confirmed | yes | microseconds | forward | mean gap between consecutive packets; 0 without gaps | Total / (packets - 1) | 100.00% of 372,834 |  |
| Fwd IAT Std | confirmed | yes | microseconds | forward | sample standard deviation (n-1) of gaps | (Max - Min) / sqrt 2 for three packets, within 1% of the largest term | 100.00% of 66,841 |  |
| Fwd IAT Max | confirmed | yes | microseconds | forward | largest gap | Total - Min for three packets, within 1% of the largest term | 100.00% of 66,841 |  |
| Fwd IAT Min | confirmed | yes | microseconds | forward | smallest gap | Total - Max for three packets, within 1% of the largest term | 100.00% of 66,841 |  |
| Bwd IAT Total | confirmed | yes | microseconds | backward | last minus first packet time in this direction | Max + Min for three packets, within 1% of the largest term | 100.00% of 20,796 |  |
| Bwd IAT Mean | confirmed | yes | microseconds | backward | mean gap between consecutive packets; 0 without gaps | Total / (packets - 1) | 100.00% of 241,084 |  |
| Bwd IAT Std | confirmed | yes | microseconds | backward | sample standard deviation (n-1) of gaps | (Max - Min) / sqrt 2 for three packets, within 1% of the largest term | 100.00% of 20,796 |  |
| Bwd IAT Max | confirmed | yes | microseconds | backward | largest gap | Total - Min for three packets, within 1% of the largest term | 100.00% of 20,796 |  |
| Bwd IAT Min | confirmed | yes | microseconds | backward | smallest gap | Total - Max for three packets, within 1% of the largest term | 100.00% of 20,796 |  |
| Fwd PSH Flags | unreliable | no | flag (0 or 1) | forward | unknown | n/a | n/a | The dataset stores only 0 or 1, and SYN is set in about 4% of TCP flows although nearly every TCP flow starts with one. The real counting rule is unknown. |
| Fwd Header Length | unreliable | no | bytes | forward | sum of TCP or UDP header sizes | between 8 and 60 bytes per packet | 95.55% of 409,215 | Corrupt in part of the dataset: zero or far above any legal header size, concentrated in DDoS and DoS rows. A model would learn the corruption. |
| Bwd Header Length | unreliable | no | bytes | backward | sum of TCP or UDP header sizes | between 8 and 60 bytes per packet | 99.94% of 302,370 | Corrupt in part of the dataset: zero or far above any legal header size, concentrated in DDoS and DoS rows. A model would learn the corruption. |
| Fwd Packets/s | confirmed | yes | packets/second | forward | packets / flow duration | forward packets / duration | 100.00% of 419,807 |  |
| Bwd Packets/s | confirmed | yes | packets/second | backward | packets / flow duration | backward packets / duration | 100.00% of 419,807 |  |
| Packet Length Max | confirmed | yes | bytes | both directions | largest payload | max of both directions | 100.00% of 419,807 |  |
| Packet Length Mean | confirmed | yes | bytes | both directions | mean payload where the first packet counts twice | Mean x (n + 1) - Total lies between 0 and the largest payload | 100.00% of 419,807 | CICFlowMeter quirk, reproduced on purpose |
| Packet Length Std | confirmed | yes | bytes | both directions | sample standard deviation where the first packet counts twice | sample deviation of [fwd, fwd, bwd] for one packet each way | 100.00% of 41,884 | CICFlowMeter quirk, reproduced on purpose |
| Packet Length Variance | confirmed | yes | bytes squared | both directions | square of Packet Length Std | Std squared | 100.00% of 419,807 |  |
| SYN Flag Count | unreliable | no | flag (0 or 1) | both directions | unknown | 1 for TCP flows | 4.29% of 325,269 | The dataset stores only 0 or 1, and SYN is set in about 4% of TCP flows although nearly every TCP flow starts with one. The real counting rule is unknown. |
| URG Flag Count | unreliable | no | flag (0 or 1) | both directions | unknown | n/a | n/a | The dataset stores only 0 or 1, and SYN is set in about 4% of TCP flows although nearly every TCP flow starts with one. The real counting rule is unknown. |
| Avg Packet Size | confirmed | yes | bytes | both directions | (total payload + first payload) / packets | Packet Length Mean x (n + 1) / n | 100.00% of 419,807 | CICFlowMeter quirk, reproduced on purpose |
| Subflow Bwd Bytes | confirmed | yes | bytes | backward | equals Bwd Packets Length Total | equals Bwd Packets Length Total | 100.00% of 419,807 |  |
| Init Fwd Win Bytes | probable | no | bytes | forward | unscaled TCP window of the first forward packet | n/a | n/a | TCP only (-1 otherwise). Reflects operating systems of the original testbed, and cannot be confirmed from the rows. |
| Init Bwd Win Bytes | probable | no | bytes | backward | unscaled TCP window of a backward packet | n/a | n/a | TCP only (-1 otherwise). Reflects operating systems of the original testbed, and CICFlowMeter versions differ on which packet is used. |
| Fwd Act Data Packets | confirmed | yes | packets | forward | packets with payload, not counting the flow's first packet | packets - 1 when every forward packet has the same payload | 100.00% of 48,952 |  |
| Fwd Seg Size Min | unreliable | no | bytes | forward | smallest TCP or UDP header | 8, or 20 to 60, bytes | 92.22% of 401,515 | Corrupt in part of the dataset: zero or far above any legal header size, concentrated in DDoS and DoS rows. A model would learn the corruption. |
| Active Mean | probable | no | microseconds | both directions | active periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Active Std | probable | no | microseconds | both directions | active periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Active Max | probable | no | microseconds | both directions | active periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Active Min | probable | no | microseconds | both directions | active periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Idle Mean | probable | no | microseconds | both directions | idle periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Idle Std | probable | no | microseconds | both directions | idle periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Idle Max | probable | no | microseconds | both directions | idle periods separated by gaps over 5 s | equals Flow IAT Max when that exceeds 5 s | 85.45% of 116,968 | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |
| Idle Min | probable | no | microseconds | both directions | idle periods separated by gaps over 5 s | n/a | n/a | The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule cannot be tested from the rows. |

Limitations:

- The original CIC packet captures are not available locally, so extracted flows were never compared with dataset rows.
- Flow ends follow CICFlowMeter's published behaviour (first FIN, or 120 s after the first packet). The rows cannot confirm it.
- The dataset has no flow with a single packet or zero duration. Such flows are stored but not scored.
- Only TCP and UDP flows are scored. ICMP and other protocols are stored for inspection.
- Part of the dataset counted 6 bytes of Ethernet padding as payload. Training treats those flows as empty, as this extractor does.
- Some source rows hold IAT values rounded to three significant digits.
- The dataset was recorded in laboratory networks. Detection quality on other networks is unknown.
