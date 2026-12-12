# Dataset assessment reports

Lethe can package an existing scan report into a customer-facing assessment page. The assessment
adds recipient and source context, an executive metric summary, and explicit interpretation notes;
the full technical scan report remains below it.

## Generate an assessment

First scan the dataset and retain the JSON report:

```bash
lethe scan ./dataset --output ./out/scan-report.json --ocr on --html ./out/scan-report.html
```

Then render a recipient-specific assessment:

```bash
lethe assessment ./out/scan-report.json \
  --organization "Robotics Lab" \
  --dataset-name "warehouse-robotics-v2" \
  --source-url "https://huggingface.co/datasets/org/warehouse-robotics-v2" \
  --revision "<immutable-commit-sha>" \
  --html ./out/assessment.html
```

Optionally attach a Dataset Passport:

```bash
lethe assessment ./out/scan-report.json \
  --organization "Robotics Lab" \
  --dataset-name "warehouse-robotics-v2" \
  --passport ./out/dataset-passport.json \
  --html ./out/assessment.html
```

The embedded browser verifier checks the passport signature against a public key supplied separately
by the reader. Use `lethe verify` to verify the passport and dataset inventory from the command line.

## Interpretation rules

- Report actual inspected counts and coverage; never extrapolate sampled detections to the full dataset.
- A zero face count means no faces were detected in the inspected sample, not that the dataset contains no faces.
- OCR pattern matches are candidate text signals, not confirmed identities or confirmed licence plates.
- Lethe does not include a dedicated licence-plate detector or object-level scene detector.
- Motion/control schema flags are review prompts, not findings of personal information.
- If a scanner is unavailable, the assessment says "Not available" rather than displaying a misleading zero.
- The assessment is not a privacy audit, legal opinion, consent verification or certification.

Do not send reports containing private dataset details to third parties without the dataset owner's
permission. For public datasets, pin and disclose the exact source revision used for the assessment.
