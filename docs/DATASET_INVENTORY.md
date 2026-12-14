# Dataset inventory

Read from the database and the files on 2026-12-14.

## CIC-IDS-Collection: the only training dataset

| Property | Value |
| --- | --- |
| File | `datasets/cic-collection.parquet` (not in Git) |
| Size | 1,026,513,455 bytes |
| SHA-256 | `666af53c788c79312b421c607289cb555c2335ae51ba39b2700a357595fa8dba` |
| Rows | 9,167,581 |
| Columns | 59: 57 numeric features, `Label` (33 values), `ClassLabel` (8 values) |
| Dataset version id | `da17fb09-9564-44f5-831a-77539a45d4f1` |

**Not in the dataset:** addresses, ports, protocol, time and the source capture. Therefore topology, hosts, window rules and
time splits are impossible for its rows, and the platform never invents these values.

Removed before splitting: 310 repeated rows and 14 rows with conflicting labels.

Columns left out because they equal another column:

| Column | Same as |
| --- | --- |
| Subflow Fwd Packets | Total Fwd Packets |
| Subflow Bwd Packets | Total Backward Packets |
| Subflow Fwd Bytes | Fwd Packets Length Total |
| Avg Fwd Segment Size | Fwd Packet Length Mean |
| Avg Bwd Segment Size | Bwd Packet Length Mean |

## Split `bc3030eb-ce91-403d-b71a-411db80873b5`

"Eligible" counts rows after the removal above. "Novel" counts test rows that do not nearly equal a training row.

| Label | Class | Eligible | Train | Validation | Test | Novel test |
| --- | --- | --- | --- | --- | --- | --- |
| Benign | Benign | 7,185,875 | 209,995 | 45,000 | 45,005 | 41,917 |
| Botnet | Botnet | 145,968 | 13,208 | 2,845 | 2,849 | 2,847 |
| Bruteforce-FTP | Bruteforce | 5,984 | 4,190 | 897 | 897 | 897 |
| Bruteforce-SSH | Bruteforce | 97,260 | 13,460 | 2,721 | 2,721 | 2,721 |
| DDoS | DDoS | 128,061 | 12,998 | 2,952 | 2,952 | 2,928 |
| DDoS-DNS | DDoS | 3,668 | 2,570 | 549 | 549 | 398 |
| DDoS-Ddossim | DDoS | 5,115 | 3,585 | 765 | 765 | 500 |
| DDoS-HOIC | DDoS | 198,861 | 13,199 | 2,852 | 2,852 | 2,488 |
| DDoS-LDAP | DDoS | 2,092 | 1,468 | 312 | 312 | 219 |
| DDoS-LOIC-HTTP | DDoS | 575,364 | 13,252 | 2,825 | 2,825 | 1,685 |
| DDoS-MSSQL | DDoS | 11,784 | 8,835 | 1,182 | 1,767 | 1,507 |
| DDoS-NTP | DDoS | 121,325 | 13,293 | 2,804 | 2,804 | 2,803 |
| DDoS-NetBIOS | DDoS | 674 | 476 | 99 | 99 | 87 |
| DDoS-SNMP | DDoS | 2,017 | 1,500 | 300 | 217 | 141 |
| DDoS-Slowloris | DDoS | 1,858 | 1,306 | 276 | 276 | 235 |
| DDoS-Syn | DDoS | 47,757 | 12,569 | 3,166 | 3,166 | 3,116 |
| DDoS-TFTP | DDoS | 98,832 | 13,005 | 3,060 | 2,837 | 392 |
| DDoS-UDP | DDoS | 28,863 | 13,232 | 2,835 | 2,835 | 1,062 |
| DDoS-UDPLag | DDoS | 8,452 | 5,920 | 1,266 | 1,266 | 983 |
| DoS-Goldeneye | DoS | 52,324 | 13,122 | 2,890 | 2,890 | 1,854 |
| DoS-Heartbleed | DoS | 11 | 7 | 2 | 2 | 2 |
| DoS-Hulk | DoS | 318,739 | 13,210 | 2,847 | 2,847 | 2,395 |
| DoS-Rudy | DoS | 699 | 495 | 102 | 102 | 58 |
| DoS-Slowbody | DoS | 621 | 435 | 93 | 93 | 80 |
| DoS-Slowheaders | DoS | 1,649 | 1,157 | 246 | 246 | 234 |
| DoS-Slowhttptest | DoS | 5,271 | 3,693 | 789 | 789 | 212 |
| DoS-Slowloris | DoS | 15,243 | 10,671 | 2,286 | 2,286 | 1,519 |
| DoS-Slowread | DoS | 2,786 | 1,952 | 417 | 417 | 150 |
| Infiltration | Infiltration | 94,854 | 13,322 | 2,790 | 2,790 | 2,630 |
| Portscan | Portscan | 2,255 | 1,583 | 336 | 336 | 335 |
| Webattack-SQLi | Webattack | 99 | 67 | 16 | 16 | 15 |
| Webattack-XSS | Webattack | 876 | 618 | 129 | 129 | 129 |
| Webattack-bruteforce | Webattack | 2,020 | 1,414 | 303 | 303 | 302 |

Totals: 419,807 training, 89,952 validation and 90,240 test rows.

## Known data problems

- Header lengths are corrupt in part of the rows, mostly DDoS and DoS.
- TCP flag columns hold only 0 or 1 by an unknown rule.
- Part of the rows counted 6 bytes of Ethernet padding as payload, including half of all port scans.
- Some rows hold times rounded to three significant digits.

[PHASE_2_RESULTS.md](PHASE_2_RESULTS.md) gives the measurements.

## Other files in `datasets/`

They belong to the old ThreatScope application and are never used to train the new models.

| File | Content |
| --- | --- |
| `threatscope_dataset.csv` | 16,000 synthetic flows of the old model |
| `ddos_attack.csv`, `sample_traffic.csv` | Sample uploads for the Streamlit interface |
| `dataset_documentation.md`, `dataset_summary.json`, `class_distribution.csv` | Description of the synthetic data |

Files uploaded through the API go to `storage/uploads`. They are analysed, never trained on.
