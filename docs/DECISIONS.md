# Decisions

Phase 1 left no decision record. D1 is read from its code. D2 to D13 are from Phase 2, D14 to D25 from Phase 3, D26 to D32 from Phase 4.

**D1. Splits keep neighbouring rows together.** The dataset has no source or time column, so each label is cut into
contiguous blocks and whole blocks are assigned to a part. Exact duplicates never cross parts. Near-duplicates do,
so results are also reported for novel rows only.

**D2. One preprocessing base, two transforms.** All models share the Phase 1 cleaning and training medians. Tree models
use its z-score. Logistic regression, the MLP and the anomaly detectors take a signed logarithm first, because flow values span
nine orders of magnitude. The pilot compared both transforms for logistic regression on validation rows.

**D3. The test split is scored once per registered model.** A database index enforces it. Settings, weights, thresholds and
active models are chosen on validation rows.

**D4. Class weights default to the square root of the balanced weight.** Full balancing would weight a web attack row about 100 times
a benign row and raise false alarms. `none` and `balanced` remain available.

**D5. Metrics include two corrections.** *Novel rows* excludes test rows that nearly equal a training row. *Natural class balance*
weights rows back to the real label frequencies, because the split holds 50% benign rows and the collection 78%.

**D6. Capture features need evidence, not matching names.** The CIC captures are not available here. Each definition was therefore
tested as an arithmetic identity on the dataset rows. Only confirmed features feed the capture model. TCP flag counts, header
sizes, windows and active or idle periods are left out.

**D7. CICFlowMeter quirks are reproduced on purpose.** The first packet counts twice in the overall length statistics and never in
`Fwd Act Data Packets`. "Fixing" this would break compatibility with the model.

**D8. Flows whose largest payload is 6 bytes count as empty in the capture feature set.** Part of the dataset counted Ethernet
padding as payload, including half of all port scans. The extractor follows the IP length and never produces that value.

**D9. Incomplete flows are never scored.** This covers single packets, zero duration, early idle timeout, eviction, and flows
open when monitoring stops. The dataset has none of them.

**D10. Ensembles must earn their cost.** An ensemble is activated only if the lower end of the 95% interval of its macro-F1 gain over its best
member is at least 0.005 on validation rows. This rule was fixed before the ensembles were trained.

**D11. Models are candidates until registered.** Training never changes what is in use.

**D12. File predictions are stored twice.** All rows go to Parquet; the first 5,000 (`TP_STORED_PREDICTIONS_PER_RUN`) also become
database records that can be explained. Any other row can be saved on request.

**D13. WebSocket updates are read from the database once a second.** Live sessions run in the API process and replays in a job process;
reading the shared tables serves both without a message broker.

**D14. Detectors stay separate.** Each source creates its own detection with its own value. There is no combined score, because a class probability, an anomaly
score and a rule count have no common scale.

**D15. A fingerprint makes detection repeatable.** It covers detector version, context and traffic, not database ids or processing times. A retry can
therefore never create a second alert.

**D16. Replays, rule tests and validation never create alerts** and never count as operational traffic. They repeat or test something that
was already analysed.

**D17. Missing values are unknown, not false.** Conditions use three-valued logic, so `not (port = 22)` does not match a flow without ports.

**D18. Windows are aligned to the UTC epoch and evaluated per capture or session.** Live processing, retries and replays build identical windows. The price is that
activity across a border can be split; `step_seconds` avoids it.

**D19. Built-in checks are heuristics with visible limits.** They exist because a single flow of a SYN scan looks like ordinary traffic to the model. They are never called
signatures.

**D20. Alerts are grouped only for the same detector, type, source and destination** within 15 minutes of each other. Other related groups are shown, not merged.

**D21. A host belongs to one capture or session.** Private addresses repeat between networks, so equal addresses are not assumed to be one machine.

**D22. Detection failure does not lose traffic.** Flows and predictions are stored first. The failure is recorded on the capture and the detection run.

**D23. Investigations and incidents share one table** (`cases`) and one number sequence. They have the same parts and differ in their states. The old `investigations` table
was left alone.

**D24. Retention is manual.** Policies are off by default, and a run needs the code of a preview of exactly the same records. Open cases protect their sources.

**D25. Rule conditions become data-frame operations or bound SQL parameters** from a fixed field list. No text of a rule or search is ever executed.

**D26. The browser calls the API directly.** A proxy in Next.js would add a second server with rules about uploads, downloads and WebSockets. The API already checks
origin and host.

**D27. API types are generated, not written.** `npm run api` writes `schema.d.ts` from the OpenAPI description. A changed field then breaks the type check and not a page.

**D28. Filters live in the address.** A filtered list can be linked, reloaded and opened from a chart.

**D29. The interface keeps detectors apart.** Confidence, anomaly score and rule values have their own names, columns and colours. Scores above the limit are never shown as percentages.

**D30. Browser tests run on an emptied copy of the database.** It keeps the dataset and the models, so results are real, and the records of the user are never touched.

**D31. Demonstration data is made from validation rows.** Training rows would flatter the models, and test rows must stay unused. Generated packets always carry the label DEMO.

**D32. Servers are started by scripts, not as Windows services.** This needs no administrator rights, and nothing runs unless someone starts it.
