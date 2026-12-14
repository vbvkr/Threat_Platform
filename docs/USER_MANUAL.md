# User manual

For analysts who use ThreatPlatform. Installation and startup are in [INSTALLATION.md](INSTALLATION.md). Guided examples are in
[MIDTERM_DEMO_GUIDE.md](MIDTERM_DEMO_GUIDE.md).

![Command Centre](screenshots/01-command-centre.png)

## Finding your way

- The menu on the left lists all pages in groups. **Ctrl+K** opens the search for pages and records.
- The button at the top right shows background work. "Ready" means that nothing is running. Open it to follow or cancel a job.
- Filters are stored in the address of the page, so a filtered view can be bookmarked.
- The table icon on a chart shows its numbers as a table.

## Reading results correctly

| You see | It means | It does not mean |
| --- | --- | --- |
| Predicted class and confidence | How sure the model is of its own choice | The probability of an attack |
| Anomaly score | Distance from benign training traffic, compared with a limit | A probability or a class |
| Rule or behaviour match | A measured value passed a limit | A known attack signature |
| Severity | How urgent a review is | How certain the detection is |
| "Unknown" or a dash | Not observed or not measured | Zero |
| Finding "Confirmed malicious" | An analyst decided it | An automatic result |

## Files with flow records

1. Open **Datasets**, choose a CSV or Parquet file and press **Upload and analyse**. A file that is already stored is refused, with a link to the stored one.
2. The tabs show the overview, rows, columns and correlations.
3. **Model compatibility** checks whether the file has the features a model needs, and names missing columns.
4. Press **Score with a model**. If the file has true labels, choose the label column; the result then includes an evaluation.
5. **File Analysis** keeps every result. Click a row to open its prediction. Download all predictions as CSV or Parquet.

Uploaded files are never used for training. Their rows have no addresses, so they create no alerts or hosts.

![Evaluation of a labelled file](screenshots/03-file-analysis-evaluation.png)

## Models

| Page | Use it to |
| --- | --- |
| Model Training | Choose target, features, algorithm and settings, then **Start training**. "Rows used" limits the time |
| Experiments | Follow a run, read its log and compare its settings; build ensembles |
| Model Comparison | Compare models that share split, target and features |
| Model Registry | Register a candidate, measure it once on the test rows, deploy it or roll back |
| Explainable AI | See which features matter for a whole model, and where models disagree |
| Model Performance | Compare behaviour in use with the measured results |
| Anomalies | Review records that the anomaly detector marked |

A trained model is a *candidate*. It changes nothing until you register and deploy it. The test rows can be used only once per model, so make all choices on
validation rows first.

### Explaining one prediction

Open a prediction and press **Explain with SHAP** or **Explain with LIME**. Bars to one side support the predicted class, bars to the other side speak
against it. **Other models** shows whether other registered models agree. Under **Your verdict** you can record whether the prediction was right. This never retrains
a model.

![Explanation of one prediction](screenshots/08-prediction-explanation.png)

## Network traffic

### Packet captures

Open **PCAP Analysis** and upload a PCAP or PCAPNG file (up to 256 MB). The platform builds flows, scores them, runs rules and checks, and creates alerts.
The tabs show the overview, flows, detections and packets. Short or incomplete flows are stored but not scored; the page gives the reason.

### Live monitoring and replay

- **Live capture** needs Npcap. Without it, the page says so. Choose an interface, confirm that you are allowed to monitor the network, and start.
  It records what this computer sees and never sends or blocks anything.
- **Replay** runs a stored capture through the same steps as live traffic. It creates no alerts and is not counted in the statistics.

### Hosts and topology

**Asset Inventory** lists each address per capture or session. Names appear only if a packet stated them. **Topology** draws who contacted whom. Select a capture
first, then click a host or connection for details.

![Topology](screenshots/15-topology.png)

## Detection rules

1. Open **Detection Rules** and create a rule. Choose **Single flow**, or **Group of flows in time** for a count within a time window.
2. Combine conditions from the list of fields. The example button fills in a working rule.
3. **Save as draft**. A draft does nothing yet.
4. Press **Test**. The test runs on stored traffic, creates no alerts, and can compare several limits.
5. Press **Enable** when the result is right. The rule applies to traffic that is analysed from then on.

Each change creates a new version; older versions stay readable. A flow without the field that a rule needs never matches.

![Rule builder](screenshots/17-rule-builder.png)

### Validation Lab

It measures detection against known labels: either labelled dataset rows for a model, or a stored capture for which you enter which flows were
attacks. Read **Missed attacks and false alarms** and **Configuration and limits** before you quote a number.

## Security operations

### Alerts

Filter the list, then open an alert. It shows the detector, the measured values and the flows behind it. Acknowledge it, investigate it, or close it as resolved or false
positive with a reason. Several alerts can be changed together. **Attack Correlation** shows alerts of the same kind between the same hosts as one group.

### Threat Hunting

Search flows, detections, alerts or hosts with combined conditions. Save a search to run it again, or export the result as CSV. **Connections** draws the
relations of one record.

### Investigations and incidents

1. Press **Investigate** on an alert, flow or host, or create an investigation by hand.
2. Press **Start work**. Add notes, findings with a verdict, linked records and files. Files are stored unchanged with a checksum; **Check** verifies it.
3. **Escalate** opens an incident that stays linked to the investigation.
4. **Resolve** asks for a resolution. A resolved case can be closed or reopened.

Cases cannot be deleted. Their history cannot be edited. "Owner" is free text, because the platform has no accounts.

![Investigation](screenshots/24-investigation.png)

## Records

| Page | Use it to |
| --- | --- |
| Threat Timeline | Read traffic, detections and actions in order |
| Historical Analysis | See traffic, detections and decisions over time |
| Re-analysis | Score a stored capture or file again with another model and list every changed prediction |
| Security Reports | Create PDF or CSV reports from stored records |
| Retention | Set how long records are kept |

Retention removes nothing by itself. Enable a policy, create a preview, read it, and confirm. Records of open cases and files needed to reproduce results are protected.

## Privacy and permission

- Analyse only captures and networks that you are allowed to inspect. Captures can contain personal data.
- Everything stays on this computer. Anyone who can use this Windows account can open the platform.
