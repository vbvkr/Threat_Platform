# ThreatScope synthetic network-flow dataset

This is purpose-built **synthetic** traffic, not packet captures or a real-world benchmark. The CSV contains exactly 16,000 independently generated flows, 28 numerical input features, and the target `Label`. Each of Normal Traffic, DDoS, DoS, Brute Force, Port Scanning, Web Attacks, Botnet and Infiltration has 2,000 examples.

## Methodology

`python -m ml.generate_dataset` uses NumPy seed 20261116. Eight probabilistic behaviour profiles describe duration, packet rate, response ratio, payload size and SYN propensity. Broad log-normal distributions overlap. Twelve percent of flows draw from a shared behaviour mixture, modelling ambiguity rather than changing labels after generation. Service and ephemeral ports are sampled independently of the target. Rows are shuffled; no identifiers, target codes, class-specific ranges or row ordering are model inputs.

Packet counts determine byte counts and rates. Byte totals determine directional means and average packet size; duration determines IAT, active and idle proxies. Flags are sampled as counts bounded by packet counts. Flags can coexist on a packet. Subflow counts equal directional totals because each synthetic row represents a single subflow. Duration is capped at 300 seconds, packet means at 1,450 bytes and maximum packet length at 1,500 bytes. These are simplified flow summaries rather than an exact reimplementation of CICFlowMeter. In particular, IAT variability, packet-length extrema/variance and active/idle values are proxies, not reconstructed from packet traces.

## Feature dictionary

| Feature | Unit / definition |
|---|---|
| Flow Duration | Microseconds from start to end |
| Total Forward Packets / Total Backward Packets | Directional packet counts |
| Total Forward Bytes / Total Backward Bytes | Directional packet-byte totals |
| Forward Packet Length Mean / Backward Packet Length Mean | Bytes per directional packet; backward mean zero when no response |
| Flow Bytes/s | Combined bytes divided by duration in seconds |
| Flow Packets/s | Combined packet count divided by duration in seconds |
| Flow IAT Mean | Duration divided by max(packet count minus one, one), microseconds |
| Flow IAT Standard Deviation | Sampled inter-arrival variability proxy, microseconds |
| SYN / ACK / RST / FIN / PSH Flag Count | Number of packets carrying the corresponding TCP flag |
| Average Packet Size | Combined bytes / combined packets |
| Active Mean / Idle Mean | Complementary active/idle duration proxies, microseconds |
| Packet Length Variance | Sampled packet-size dispersion proxy, squared bytes |
| Down/Up Ratio | Backward / forward packet counts |
| Destination Port / Source Port | Integer service / ephemeral port numbers |
| Header Length | Combined packet count times sampled header size, bytes |
| Subflow Forward Packets / Subflow Backward Packets | Directional packet counts for the single synthetic subflow |
| Minimum Packet Length / Maximum Packet Length | Lower / upper packet-length proxies, bytes |
| Label | Ground-truth simulated behaviour category; never a predictor input |

## Validation and evaluation

`python -m ml.dataset_analysis` reads the generated CSV and checks row/class counts, missing values, duplicate full rows, duplicate feature rows, numerical types, finiteness and derived byte/packet relationships. Actual counts, types and descriptive statistics are in `dataset_summary.json`; counts are also in `class_distribution.csv`.

The 80/20 stratified split contains 12,800 training and 3,200 test rows (1,600/400 per class). Split indices are persisted. Three-fold stratified cross-validation runs only on training rows; mean macro F1 chooses the deployment algorithm before test predictions. Preprocessing is fitted inside each fold. The test set is evaluated once for all six models and is never used for tuning or selection. Precision, recall and F1 in the comparison are macro averages; weighted F1 is reported separately. Timings are wall-clock measurements on this machine, not universal latency guarantees.

## Limitations

Synthetic performance measures recovery of this generator's assumptions, not operational threat detection. Single-flow metadata cannot establish distributed origin (DDoS), distinguish every DoS behaviour, or reliably identify application payload attacks such as SQL injection and XSS. Web Attacks represents simulated aggregate traffic behaviour only. Botnet and infiltration likewise require contextual evidence in practice. Balanced priors differ from real traffic. Correlated derived features can divide SHAP credit among themselves. Attribution is not causation; uncalibrated model probability is not verified accuracy. Independent, appropriately authorized real-capture validation, temporal/site holdouts and calibration are required before operational use.

References for implementation: [scikit-learn leakage prevention](https://scikit-learn.org/stable/common_pitfalls.html), [SHAP TreeExplainer output conventions](https://shap.readthedocs.io/en/stable/generated/shap.TreeExplainer.html).
