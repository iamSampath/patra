"""Reduce PDF file size."""
from __future__ import annotations

import os

import pymupdf

LEVELS = {
    # name: (images above this dpi are downsampled, target dpi, jpeg quality)
    "Light (best quality)": (200, 150, 85),
    "Balanced": (150, 120, 70),
    "Strong (smallest file)": (100, 72, 50),
}


def compress(doc: pymupdf.Document, out_path: str, level: str = "Balanced", progress=None) -> tuple[int, int]:
    """Save a smaller copy: downsample and recompress images, subset fonts, drop unused objects.
    Returns (bytes_before, bytes_after)."""
    before = len(doc.tobytes())
    work = pymupdf.open("pdf", doc.tobytes())
    threshold, target, quality = LEVELS[level]
    if progress:
        progress(0, 3)
    work.rewrite_images(dpi_threshold=threshold, dpi_target=target, quality=quality, lossy=True,
                        lossless=True, bitonal=False, color=True, gray=True)
    if progress:
        progress(1, 3)
    try:
        work.subset_fonts()
    except Exception:  # noqa: BLE001  some fonts can't be subset; keep going
        pass
    if progress:
        progress(2, 3)
    work.save(out_path, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True,
              use_objstms=1)
    after = os.path.getsize(out_path)
    if after >= before:
        # Nothing to gain: keep the original bytes rather than a bigger file.
        with open(out_path, "wb") as f:
            f.write(doc.tobytes(garbage=4, deflate=True, use_objstms=1))
        after = os.path.getsize(out_path)
    return before, after
