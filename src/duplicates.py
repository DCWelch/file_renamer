"""Conservative exact-pixel matching for still photos, independent of metadata."""

from collections import defaultdict
import hashlib
from pathlib import Path

from PIL import Image, ImageOps


def photo_signature(image):
    # Never discard animation, extra HEIF images, or precision lost by RGB conversion.
    if getattr(image, 'n_frames', 1) != 1:
        return None
    if image.mode not in ('RGB', 'RGBA', 'L', 'LA', 'P') or image.info.get('bit_depth', 8) > 8:
        return None
    width, height = image.size
    if image.getexif().get(274) in (5, 6, 7, 8):
        width, height = height, width
    # Equal pixels with different color profiles need not display identically.
    # Keep such files rather than rounding through a color-space conversion.
    return width, height, image.info.get('icc_profile') or b''


def pixel_bytes(image):
    with ImageOps.exif_transpose(image) as oriented:
        with oriented.convert('RGBA') as rgba:
            return rgba.tobytes()


def find_duplicate_photos(files, report, preferred=()):
    """Return (duplicate, retained) pairs; retain unreadable/unsupported images.

    Read headers first. Decode only photos in matching dimension/profile groups.
    Fingerprints narrow comparisons; exact bytes confirm every duplicate.
    """
    extensions = Image.registered_extensions()
    photos = [path for path in files if Path(path).suffix.lower() in extensions]
    groups = defaultdict(list)
    for index, path in enumerate(photos, 1):
        report(f'Checking photo dimensions {index}/{len(photos)}: {Path(path).name}')
        try:
            with Image.open(path) as image:
                signature = photo_signature(image)
            if signature is not None:
                groups[signature].append(path)
            else:
                report(f'Duplicate check skipped (multi-image or unsupported precision/mode): {path}')
        except Exception as error:
            report(f'Duplicate check skipped for {path}: {error}')

    preferred = set(preferred)
    candidates = sum(len(paths) for paths in groups.values() if len(paths) > 1)
    checked = 0
    duplicates = []
    for signature, paths in groups.items():
        if len(paths) < 2:
            continue
        representatives = defaultdict(list)
        for path in sorted(paths, key=lambda value: (value not in preferred, str(value).casefold(), str(value))):
            checked += 1
            report(f'Comparing photo pixels {checked}/{candidates}: {Path(path).name}')
            try:
                with Image.open(path) as image:
                    if photo_signature(image) != signature:
                        continue
                    pixels = pixel_bytes(image)
                fingerprint = hashlib.sha256(pixels).digest()
                match = None
                for retained in representatives[fingerprint]:
                    with Image.open(retained) as image:
                        if photo_signature(image) == signature and pixel_bytes(image) == pixels:
                            match = retained
                            break
                if match is not None:
                    duplicates.append((path, match))
                else:
                    representatives[fingerprint].append(path)
                del pixels
            except Exception as error:
                report(f'Duplicate check skipped for {path}: {error}')
    return duplicates
