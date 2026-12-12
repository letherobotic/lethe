"""Per-frame image quality checks.

These do not detect privacy risks. They measure how much a negative result can be trusted:
a face scanner that sees nothing in a black, blurred or washed-out frame has learned nothing.
Thresholds are deliberately simple and documented so they can be audited and tuned.
"""

from dataclasses import dataclass
from typing import Any

DARK_MEAN_LUMA = 50.0          # mean gray level (0-255) below which a frame is "low light"
LOW_CONTRAST_STD = 22.0        # gray-level standard deviation below which contrast is low
BLUR_LAPLACIAN_VARIANCE = 50.0  # variance of the Laplacian (frame scaled to <=640px) below this
GLARE_PIXEL_LUMA = 250         # pixels at or above this gray level count as blown-out
GLARE_MIN_FRACTION = 0.04      # share of blown-out pixels that marks glare / reflection
QUALITY_LIMITED_SHARE = 0.5    # a video is quality-limited when this share of samples is degraded
_BLUR_MAX_SIDE = 640


@dataclass(frozen=True, slots=True)
class FrameQuality:
    low_light: bool
    low_contrast: bool
    blurry: bool
    glare: bool

    @property
    def degraded(self) -> bool:
        return self.low_light or self.low_contrast or self.blurry or self.glare


def analyze_frame(cv2: Any, frame: Any) -> FrameQuality:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mean = float(gray.mean())
    std = float(gray.std())
    glare_fraction = float((gray >= GLARE_PIXEL_LUMA).mean())
    height, width = gray.shape[:2]
    longest = max(height, width)
    small = gray
    if longest > _BLUR_MAX_SIDE:
        scale = _BLUR_MAX_SIDE / longest
        small = cv2.resize(gray, (max(1, round(width * scale)), max(1, round(height * scale))))
    sharpness = float(cv2.Laplacian(small, cv2.CV_64F).var())
    return FrameQuality(
        low_light=mean < DARK_MEAN_LUMA,
        low_contrast=std < LOW_CONTRAST_STD,
        blurry=sharpness < BLUR_LAPLACIAN_VARIANCE,
        glare=glare_fraction >= GLARE_MIN_FRACTION,
    )
