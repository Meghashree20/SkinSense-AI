"""Download ACNE04 images and annotations without overwriting existing files."""

import argparse
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
from PIL import Image, UnidentifiedImageError


BASE_DIR = Path(__file__).resolve().parents[1] / "ACNE04"
ANNOTATION_COLUMNS = (
    "filename",
    "severity",
    "level",
    "lesion_count",
    "lesion_boxes",
    "split",
    "image_path",
)


def _safe_filename(value: object) -> str:
    filename = str(value).strip()
    if not filename or Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise ValueError(f"Unsafe dataset filename: {filename!r}")
    return filename


def _json_default(value: object):
    if hasattr(value, "tolist"):
        return value.tolist()
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"Unsupported annotation value: {type(value).__name__}")


def _save_image_if_missing(raw_image: dict, destination: Path) -> bool:
    if destination.exists():
        try:
            with Image.open(destination) as existing:
                existing.verify()
        except (OSError, UnidentifiedImageError) as exc:
            raise ValueError(
                f"Existing image is invalid and was not replaced: {destination}"
            ) from exc
        return False

    image_bytes = raw_image.get("bytes")
    if image_bytes is None:
        source_path = raw_image.get("path")
        if not source_path or not Path(source_path).is_file():
            raise ValueError(f"ACNE04 did not provide raw bytes for {destination.name}")
        with Path(source_path).open("rb") as source_file:
            image_bytes = source_file.read()
    if not isinstance(image_bytes, bytes) or not image_bytes:
        raise ValueError(f"ACNE04 provided empty or invalid bytes for {destination.name}")

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".download-",
            suffix=destination.suffix,
            dir=destination.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(image_bytes)
        try:
            with Image.open(temporary_path) as image:
                image.verify()
        except (OSError, UnidentifiedImageError) as exc:
            raise ValueError(f"Invalid source image data for {destination.name}") from exc
        try:
            os.link(temporary_path, destination)
        except FileExistsError:
            with Image.open(destination) as existing:
                existing.verify()
            return False
        return True
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _write_annotations_if_missing(frame: pd.DataFrame, destination: Path) -> bool:
    if destination.exists():
        return False

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            prefix=".annotations-",
            suffix=".csv",
            dir=destination.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
        frame.to_csv(temporary_path, index=False)
        try:
            os.link(temporary_path, destination)
        except FileExistsError:
            return False
        return True
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def download_dataset(base_dir: Path = BASE_DIR) -> None:
    """Fetch missing raw images and create annotations.csv only when absent."""
    base_dir = Path(base_dir)
    image_dir = base_dir / "images"
    annotations_path = base_dir / "annotations.csv"
    image_dir.mkdir(parents=True, exist_ok=True)

    existing_annotations = None
    missing_filenames: set[str] | None = None
    if annotations_path.is_file():
        existing_annotations = pd.read_csv(annotations_path)
        missing_columns = set(ANNOTATION_COLUMNS) - set(existing_annotations.columns)
        if missing_columns:
            raise ValueError(
                f"{annotations_path} is missing columns: "
                f"{', '.join(sorted(missing_columns))}"
            )
        filenames = [_safe_filename(name) for name in existing_annotations["filename"]]
        missing_filenames = {
            filename for filename in filenames if not (image_dir / filename).is_file()
        }
        if not missing_filenames:
            print("Annotations and raw images already exist; nothing downloaded.")
            return

    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "Install Data requirements before downloading ACNE04."
        ) from exc

    print("Loading Layered-Labs/ACNE04...")
    from datasets import Image as DatasetImage

    data = load_dataset("Layered-Labs/ACNE04")["train"].cast_column(
        "image",
        DatasetImage(decode=False),
    )
    records = []
    seen_filenames: set[str] = set()
    missing_found: set[str] = set()
    images_saved = 0

    for sample in data:
        filename = _safe_filename(sample["file_name"])
        if filename in seen_filenames:
            raise ValueError(f"Duplicate filename in ACNE04 dataset: {filename}")
        seen_filenames.add(filename)

        image_path = image_dir / filename
        if missing_filenames is None or filename in missing_filenames:
            if _save_image_if_missing(sample["image"], image_path):
                images_saved += 1
            missing_found.add(filename)

        if existing_annotations is None:
            records.append(
                {
                    "filename": filename,
                    "severity": sample["severity"],
                    "level": sample["level"],
                    "lesion_count": sample["num_lesions_annotated"],
                    "lesion_boxes": json.dumps(
                        sample["lesion_boxes"],
                        default=_json_default,
                        separators=(",", ":"),
                    ),
                    "split": sample["split"],
                    "image_path": f"images/{filename}",
                }
            )

    if missing_filenames is not None:
        not_found = missing_filenames - missing_found
        if not_found:
            raise ValueError(
                "Existing annotations reference files absent from the dataset: "
                + ", ".join(sorted(not_found)[:10])
            )
        print(f"Restored {images_saved} missing raw images; annotations.csv unchanged.")
        return

    frame = pd.DataFrame(records, columns=ANNOTATION_COLUMNS)
    if frame.empty:
        raise ValueError("The ACNE04 train partition contained no records.")
    created = _write_annotations_if_missing(frame, annotations_path)
    if not created:
        raise FileExistsError(
            f"{annotations_path} appeared during download and was not overwritten."
        )
    print(f"Saved {images_saved} raw images to {image_dir}")
    print(f"Created {annotations_path} with {len(frame)} records")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=BASE_DIR)
    args = parser.parse_args()
    download_dataset(args.base_dir)


if __name__ == "__main__":
    main()
