"""Measure face-detection recall under degraded conditions on YOUR labelled images.

Usage:  python benchmarks/eval_faces.py ./images [--model auto|haar|yunet] [--negatives ./no_faces]

Every image in the folder must contain at least one clearly visible face (e.g. a sample of
WIDER FACE / your own consented test set). The script degrades each image (low light, blur,
noise, JPEG, small, rotated) and reports the share of images in which at least one face is
still detected, for the plain detector and for the robust mode. With --negatives, a folder of
images containing no faces is scanned and the false-positive rate is reported for both modes.
Publish these numbers with
your scan reports; recall on synthetic degradations is only a proxy for real footage.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np

from lethe.scan.faces import RobustFaceDetector, create_face_detector

CONDITIONS = {
    "original": lambda f, rng: f,
    "low light (x0.15)": lambda f, rng: (f * 0.15).astype(np.uint8),
    "very low light (x0.08)": lambda f, rng: (f * 0.08).astype(np.uint8),
    "blur (sigma 4)": lambda f, rng: cv2.GaussianBlur(f, (0, 0), 4),
    "noise (sd 30)": lambda f, rng: np.clip(
        f.astype(np.float32) + rng.normal(0, 30, f.shape), 0, 255
    ).astype(np.uint8),
    "jpeg quality 10": lambda f, rng: cv2.imdecode(
        cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 10])[1], 1
    ),
    "downscaled to 160px": lambda f, rng: cv2.resize(
        f, (160, max(1, round(160 * f.shape[0] / f.shape[1])))
    ),
    "rotated 90 degrees": lambda f, rng: cv2.rotate(f, cv2.ROTATE_90_CLOCKWISE),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("images", type=Path)
    parser.add_argument("--model", choices=["auto", "haar", "yunet"], default="auto")
    parser.add_argument(
        "--negatives", type=Path, default=None,
        help="Folder of images without faces, used to measure the false-positive rate.",
    )
    args = parser.parse_args()

    paths = sorted(p for p in args.images.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    frames = [img for p in paths if (img := cv2.imread(str(p))) is not None]
    if not frames:
        raise SystemExit("No readable images found.")
    base = create_face_detector(args.model)
    robust = RobustFaceDetector(base)
    rng = np.random.default_rng(0)
    print(f"detector: {base.name} ({base.version}); images: {len(frames)}\n")
    print(f"{'condition':26s} {'plain':>8s} {'robust':>8s}")
    for label, degrade in CONDITIONS.items():
        degraded = [degrade(f, rng) for f in frames]
        plain = sum(1 for f in degraded if base.count_faces(f) > 0) / len(degraded)
        boosted = sum(1 for f in degraded if robust.count_faces(f) > 0) / len(degraded)
        print(f"{label:26s} {plain:8.0%} {boosted:8.0%}")

    if args.negatives is not None:
        if not args.negatives.is_dir():
            raise SystemExit(f"Negative-image folder does not exist: {args.negatives}")
        neg_paths = sorted(
            p for p in args.negatives.iterdir()
            if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
        )
        negatives = [img for p in neg_paths if (img := cv2.imread(str(p))) is not None]
        if not negatives:
            raise SystemExit("No readable negative images found.")
        plain_fp = sum(1 for frame in negatives if base.count_faces(frame) > 0) / len(negatives)
        robust_fp = sum(1 for frame in negatives if robust.count_faces(frame) > 0) / len(negatives)
        print(f"\nfalse positives on {len(negatives)} face-free images (lower is better)")
        print(f"{'face-free images flagged':26s} {plain_fp:8.0%} {robust_fp:8.0%}")


if __name__ == "__main__":
    main()
