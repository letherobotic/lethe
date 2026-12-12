"""On-screen / in-scene text scanning with a local OCR engine (RapidOCR, offline).

Recognised text is analysed in memory for sensitive *patterns* and then discarded. Reports
contain region counts and per-pattern counts only, never the text itself.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from lethe.core.errors import MediaDependencyError

OCR_INSTALL_HINT = "Install OCR support with: pip install 'lethe-dataset[ocr]'"
MIN_CONFIDENCE = 0.5
STRONG_MEAN_CONFIDENCE = 0.9

_PATTERNS: dict[str, re.Pattern[str]] = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "url": re.compile(r"(?:https?://|www\.)[^\s]+", re.IGNORECASE),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,3}[ .-]?)?(?:\(?\d{2,4}\)?[ .-]?){2,4}\d{2,4}(?!\d)"),
    "national_id_like": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    "ip_address": re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"),
    # Loose heuristic, NOT a licence-plate detector: letters+digits groups typical of plates.
    "plate_like": re.compile(r"(?<![A-Z0-9])[A-Z]{1,3}[- ]?\d{2,4}[- ]?[A-Z]{0,3}(?![A-Z0-9])"),
}
_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value = value * 2 - 9 if value * 2 > 9 else value * 2
        total += value
    return total % 10 == 0


def find_patterns(text: str) -> dict[str, int]:
    """Count sensitive-looking patterns in recognised text (values are not returned)."""
    counts: dict[str, int] = {}
    for name, pattern in _PATTERNS.items():
        if name == "phone":
            hits = [m for m in pattern.findall(text) if 9 <= sum(c.isdigit() for c in m) <= 12]
        else:
            hits = pattern.findall(text)
        if hits:
            counts[name] = len(hits)
    cards = [
        m for m in _CARD_CANDIDATE.findall(text)
        if 13 <= sum(c.isdigit() for c in m) <= 19
        and _luhn_valid("".join(c for c in m if c.isdigit()))
    ]
    if cards:
        counts["payment_card"] = len(cards)
    return counts


@dataclass(frozen=True, slots=True)
class TextRegionDetection:
    """Sensitive-text region metadata; recognized text itself is deliberately excluded."""

    bounding_box: tuple[float, float, float, float]
    categories: tuple[str, ...]
    confidence: float


@dataclass(frozen=True, slots=True)
class TextFrameResult:
    regions: int = 0
    patterns: dict[str, int] = field(default_factory=dict)
    detections: tuple[TextRegionDetection, ...] = ()


class TextScanner:
    """RapidOCR wrapper with enhancement and mirror variants for hard frames."""

    name = "rapidocr"
    VARIANTS = ("original", "mirror", "clahe_gamma", "upscale2x")

    def __init__(self) -> None:
        try:
            from rapidocr import RapidOCR
        except ImportError as exc:
            raise MediaDependencyError(f"RapidOCR is not installed. {OCR_INSTALL_HINT}") from exc
        from lethe.scan._deps import import_cv2

        self._cv2 = import_cv2()
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        try:
            self._engine = RapidOCR()
            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        except Exception as exc:
            raise MediaDependencyError(f"RapidOCR could not start: {type(exc).__name__}") from exc
        from importlib import metadata

        self.version = f"rapidocr-{metadata.version('rapidocr')}"
        self.parameters: dict[str, str | int | float] = {
            "min_confidence": MIN_CONFIDENCE,
            "variants": ",".join(self.VARIANTS),
        }

    def _recognise(
        self, image: Any
    ) -> tuple[list[tuple[str, float, tuple[float, float, float, float] | None]], int]:
        """Return confident readings with optional boxes; raw text stays in process memory."""
        result = self._engine(image)
        texts = getattr(result, "txts", None)
        scores = getattr(result, "scores", None)
        boxes = getattr(result, "boxes", None)
        if not texts:
            return [], 0
        confident = []
        score_values = scores if scores is not None else ()
        for index, (text, score) in enumerate(zip(texts, score_values, strict=False)):
            score_value = float(score)
            if score_value < MIN_CONFIDENCE:
                continue
            box = None
            if boxes is not None and index < len(boxes):
                points = boxes[index]
                try:
                    xs = [float(point[0]) for point in points]
                    ys = [float(point[1]) for point in points]
                    if xs and ys:
                        box = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
                except (TypeError, ValueError, IndexError):
                    box = None
            confident.append((str(text), score_value, box))
        return confident, len(texts)

    def _variant(self, name: str, frame: Any) -> Any | None:
        if name == "original":
            return frame
        cv2 = self._cv2
        if name == "mirror":
            return cv2.flip(frame, 1)
        if name == "upscale2x":
            height, width = frame.shape[:2]
            if max(height, width) > 960:
                return None
            return cv2.resize(frame, (width * 2, height * 2), interpolation=cv2.INTER_CUBIC)
        if name == "clahe_gamma":
            import numpy as np

            lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
            lightness, a, b = cv2.split(lab)
            lightness = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(lightness)
            if float(lightness.mean()) < 90.0:
                table = bytes(min(255, round(255 * (i / 255) ** 0.6)) for i in range(256))
                lightness = cv2.LUT(lightness, np.frombuffer(table, "uint8"))
            return cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR)
        return None

    def scan_frame(self, frame: Any, *, degraded: bool = False) -> TextFrameResult:
        """Read the frame; try variants only when the first reading is weak or the frame is hard.

        Variants run when (a) text regions were found but read with low confidence (typical of
        mirrored or distorted text), (b) the reading is confident but weak on average, or
        (c) nothing was found and the frame was flagged as degraded. The best reading (largest
        summed confidence) wins, which also selects the mirrored variant for reflections.
        """
        best: list[tuple[str, float, tuple[float, float, float, float] | None]] = []
        best_score = 0.0
        best_variant = "original"
        for position, name in enumerate(self.VARIANTS):
            variant = self._variant(name, frame)
            if variant is None:
                continue
            reading, raw_regions = self._recognise(variant)
            score = sum(confidence for _text, confidence, _box in reading)
            if score > best_score:
                best, best_score, best_variant = reading, score, name
            if position == 0:
                mean = best_score / len(best) if best else 0.0
                weak = (raw_regions > 0 and mean < STRONG_MEAN_CONFIDENCE) or (
                    raw_regions == 0 and degraded
                )
                if not weak:
                    break
            elif best and best_score / len(best) >= STRONG_MEAN_CONFIDENCE:
                break
        if not best:
            return TextFrameResult()
        joined = "\n".join(text for text, _confidence, _box in best)
        detections = []
        frame_height, frame_width = frame.shape[:2]
        for text, confidence, box in best:
            categories = tuple(sorted(find_patterns(text)))
            if box is None or not categories:
                continue
            x, y, width, height = box
            if best_variant == "mirror":
                x = frame_width - (x + width)
            elif best_variant == "upscale2x":
                x, y, width, height = x / 2, y / 2, width / 2, height / 2
            x = max(0.0, min(float(frame_width), x))
            y = max(0.0, min(float(frame_height), y))
            width = max(0.0, min(float(frame_width) - x, width))
            height = max(0.0, min(float(frame_height) - y, height))
            if width <= 0 or height <= 0:
                continue
            detections.append(
                TextRegionDetection(
                    bounding_box=(x, y, width, height),
                    categories=categories,
                    confidence=confidence,
                )
            )
        return TextFrameResult(
            regions=len(best),
            patterns=find_patterns(joined),
            detections=tuple(detections),
        )
