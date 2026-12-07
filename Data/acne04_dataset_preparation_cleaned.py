"""Validate ACNE04 annotations and create deterministic split CSVs."""

import argparse
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
from PIL import Image
from sklearn.model_selection import train_test_split


BASE_DIR = Path(__file__).resolve().parents[1] / "ACNE04"
ANNOTATION_COLUMNS = {
    "filename",
    "severity",
    "lesion_count",
    "lesion_boxes",
    "split",
}
SPLIT_FILES = {
    "train": "train.csv",
    "validation": "validation.csv",
    "test": "test.csv",
}


def _safe_filename(value: object) -> str:
    if pd.isna(value):
        raise ValueError("Annotations contain an empty filename")
    filename = str(value).strip()
    if not filename or Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise ValueError(f"Unsafe annotation filename: {filename!r}")
    return filename


def _validate_annotations(base_dir: Path) -> pd.DataFrame:
    annotations_path = base_dir / "annotations.csv"
    if not annotations_path.is_file():
        raise FileNotFoundError(f"Run acne04_dataset_download.py first: {annotations_path}")

    frame = pd.read_csv(annotations_path)
    missing_columns = ANNOTATION_COLUMNS - set(frame.columns)
    if missing_columns:
        raise ValueError(
            f"{annotations_path} is missing columns: "
            f"{', '.join(sorted(missing_columns))}"
        )
    if frame.empty:
        raise ValueError(f"Annotations are empty: {annotations_path}")

    filenames = [_safe_filename(value) for value in frame["filename"]]
    if len(filenames) != len(set(filenames)):
        raise ValueError("Annotations contain duplicate filenames")
    frame["filename"] = filenames

    unexpected_splits = set(frame["split"].dropna().astype(str)) - {"train", "test"}
    if unexpected_splits:
        raise ValueError(
            "Expected source splits 'train' and 'test'; found: "
            + ", ".join(sorted(unexpected_splits))
        )
    if frame["split"].isna().any():
        raise ValueError("Annotations contain an empty source split")

    for row in frame.to_dict(orient="records"):
        image_path = base_dir / "images" / row["filename"]
        if not image_path.is_file():
            raise FileNotFoundError(f"Raw image not found: {image_path}")
        try:
            with Image.open(image_path) as image:
                image.verify()
            with Image.open(image_path) as image:
                width, height = image.size
            boxes = json.loads(row["lesion_boxes"])
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            raise ValueError(f"Invalid image or annotation for {row['filename']}") from exc

        keys = ("xmin", "ymin", "xmax", "ymax")
        if not isinstance(boxes, dict) or any(key not in boxes for key in keys):
            raise ValueError(f"Missing bounding-box coordinates for {row['filename']}")
        arrays = [boxes[key] for key in keys]
        if any(not isinstance(values, list) for values in arrays):
            raise ValueError(f"Bounding-box coordinates must be arrays for {row['filename']}")
        if len({len(values) for values in arrays}) != 1:
            raise ValueError(f"Bounding-box coordinate lengths differ for {row['filename']}")
        if len(arrays[0]) != int(row["lesion_count"]):
            raise ValueError(f"Lesion count differs from boxes for {row['filename']}")

        for index, values in enumerate(zip(*arrays)):
            try:
                xmin, ymin, xmax, ymax = (float(value) for value in values)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Non-numeric box {index} for {row['filename']}"
                ) from exc
            if not (0 <= xmin < xmax <= width and 0 <= ymin < ymax <= height):
                raise ValueError(
                    f"Out-of-bounds or degenerate box {index} for {row['filename']}"
                )

    return frame


def _validate_existing_splits(base_dir: Path, frame: pd.DataFrame) -> dict[str, int]:
    expected_names = set(frame["filename"])
    split_names: dict[str, set[str]] = {}
    counts = {}
    for split, filename in SPLIT_FILES.items():
        path = base_dir / filename
        existing = pd.read_csv(path)
        if "filename" not in existing:
            raise ValueError(f"{path} is missing the filename column")
        names = {_safe_filename(value) for value in existing["filename"]}
        split_names[split] = names
        counts[split] = len(existing)

    if (
        split_names["train"] & split_names["validation"]
        or split_names["train"] & split_names["test"]
        or split_names["validation"] & split_names["test"]
    ):
        raise ValueError("Existing split CSVs contain overlapping filenames")
    if set.union(*split_names.values()) != expected_names:
        raise ValueError("Existing split CSVs do not match annotations.csv")
    return counts


def prepare_splits(base_dir: Path = BASE_DIR) -> dict[str, int]:
    """Validate source data and create split CSVs only when none already exist."""
    base_dir = Path(base_dir)
    frame = _validate_annotations(base_dir)
    paths = {split: base_dir / name for split, name in SPLIT_FILES.items()}
    existing = [path for path in paths.values() if path.exists()]
    if existing:
        if len(existing) != len(paths):
            raise FileExistsError(
                "Only some split CSVs exist. They were left unchanged; inspect them "
                "before moving them aside to regenerate all splits."
            )
        counts = _validate_existing_splits(base_dir, frame)
        print("Existing split CSVs validated and left unchanged.")
        return counts

    train_val = frame.loc[frame["split"] == "train"].copy()
    test_data = frame.loc[frame["split"] == "test"].copy()
    if train_val.empty or test_data.empty:
        raise ValueError("Both original train and test partitions must contain images.")
    try:
        train_data, validation_data = train_test_split(
            train_val,
            test_size=0.1765,
            random_state=42,
            stratify=train_val["severity"],
        )
    except ValueError as exc:
        raise ValueError(
            "Cannot create a stratified validation split; check severity class counts."
        ) from exc

    split_frames = {
        "train": train_data,
        "validation": validation_data,
        "test": test_data,
    }
    all_names = [set(split["filename"]) for split in split_frames.values()]
    if any(
        all_names[left] & all_names[right]
        for left in range(len(all_names))
        for right in range(left + 1, len(all_names))
    ):
        raise ValueError("Generated splits contain overlapping filenames")
    if set.union(*all_names) != set(frame["filename"]):
        raise ValueError("Generated splits do not cover all annotations")

    staging_dir = Path(tempfile.mkdtemp(prefix=".splits-", dir=base_dir))
    published_paths = []
    try:
        for split, split_frame in split_frames.items():
            split_frame.to_csv(staging_dir / SPLIT_FILES[split], index=False)
        for split, path in paths.items():
            os.link(staging_dir / SPLIT_FILES[split], path)
            published_paths.append(path)
    except Exception:
        for path in published_paths:
            path.unlink(missing_ok=True)
        raise
    finally:
        if staging_dir.exists():
            for child in staging_dir.iterdir():
                child.unlink()
            staging_dir.rmdir()

    counts = {split: len(split_frame) for split, split_frame in split_frames.items()}
    for split, count in counts.items():
        print(f"{split}: {count} images")
    print(f"Total: {sum(counts.values())} images")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=BASE_DIR)
    args = parser.parse_args()
    prepare_splits(args.base_dir)


if __name__ == "__main__":
    main()
