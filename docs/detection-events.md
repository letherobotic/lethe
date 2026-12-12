# Detection Events

## Purpose

Scan Report schema v0.5.0 adds a bounded, structured event stream for findings that can be located in sampled video frames. Events are designed for review workflows, supervised remediation and future timeline interfaces.

The initial event categories are:

- `face`: a face detector returned a bounding box.
- `sensitive_text`: OCR recognized a region containing one or more configured sensitive-looking patterns.

Aggregate per-video counters remain available for compatibility and summary reporting.

## Event contract

Each event contains:

| Field | Meaning |
|---|---|
| `event_id` | Unique identifier for this report event. |
| `path_id` | Salted, report-scoped file identifier; never a raw path. |
| `modality` | Currently `video`. |
| `category` | `face` or `sensitive_text`. |
| `signals` | Pattern labels only, such as `email` or `phone`; never recognized text. |
| `frame_index` | Zero-based source frame index. |
| `timestamp_seconds` | Frame index divided by the reported source FPS, when FPS is known. |
| `bounding_box` | Pixel-space `x`, `y`, `width` and `height` in the original frame. |
| `frame_width`, `frame_height` | Dimensions of the original frame. |
| `confidence` | Detector confidence in [0, 1], when the backend exposes one. Haar detections may omit it. |
| `detector`, `detector_version` | Detector identity and version used for the finding. |

Bounding boxes from enhanced, mirrored, upscaled or rotated detector variants are mapped back to the original frame coordinate space before being reported.

## Privacy and security properties

- Events contain no frame bytes, image crops, face embeddings, recognized text or raw dataset paths.
- OCR text is inspected in memory to derive pattern labels and then discarded.
- File references use the same salted path identifiers as the rest of the Scan Report.
- Coordinates and timestamps can still reveal contextual information. Treat reports as potentially sensitive operational data and share them only with authorized recipients.
- Event identifiers are report-local identifiers, not persistent identities for people or objects.

## Resource bounds

Event generation is bounded to 1,000 candidate events per video and 10,000 events per report. The report sets `events_truncated: true` if either bound is reached. Aggregate counters continue to be computed independently, so a truncated event list must never be interpreted as a complete list of detections.

The frame sampler remains bounded by the existing SamplingPolicy. Events therefore describe sampled frames only; they do not imply continuous video coverage.

## Confidence and limitations

A confidence value is emitted only when the detector provides one. It is not a calibrated probability that the finding is correct. Haar detections have no confidence score in this interface.

OCR events require a valid text-region polygon from the OCR backend. If the backend returns recognized text without a usable box, the aggregate OCR counters remain available but no spatial event is emitted for that region.

The current event model is video-oriented. Parquet and container metadata findings remain represented by their existing structured records and aggregate fields; they are not converted into video events.

## Compatibility

Older Scan Report versions remain readable. The `events` field defaults to an empty tuple when loading earlier reports. Consumers should tolerate unknown future categories and schema versions rather than assuming all findings have the same geometry.

## Validation

The test suite covers event serialization, bounding-box validation, confidence bounds, timestamp derivation, OCR pattern labels, and the absence of raw paths or recognized text in serialized reports.
