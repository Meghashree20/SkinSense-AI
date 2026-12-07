"""Convert ACNE04 pixel-coordinate annotations to a YOLO dataset."""

import argparse
import json
import math
import os
import shutil
import tempfile
from pathlib import Path

import pandas as pd
import yaml
from PIL import Image


BASE_DIR = Path(__file__).resolve().parents[1] / "ACNE04"
SPLITS = {
    "train": "train.csv",
    "validation": "validation.csv",
    "test": "test.csv",
}
REQUIRED_COLUMNS = {"filename", "lesion_boxes"}


def _safe_filename(value: object) -> str:
    if pd.isna(value):
        raise ValueError("A split CSV contains an empty filename")
    filename = str(value).strip()
    if not filename or Path(filename).name != filename or "/" in filename or "\\" in filename:
        raise ValueError(f"Unsafe image filename: {filename!r}")
    return filename


def _read_splits(base_dir: Path) -> dict[str, list[dict]]:
    rows_by_split: dict[str, list[dict]] = {}
    seen_filenames: set[str] = set()
    seen_stems: set[str] = set()

    for split, csv_name in SPLITS.items():
        csv_path = base_dir / csv_name
        if not csv_path.is_file():
            raise FileNotFoundError(f"Split CSV not found: {csv_path}")

        frame = pd.read_csv(csv_path)
        missing_columns = REQUIRED_COLUMNS - set(frame.columns)
        if missing_columns:
            raise ValueError(
                f"{csv_path} is missing columns: {', '.join(sorted(missing_columns))}"
            )
        if frame.empty:
            raise ValueError(f"Split CSV is empty: {csv_path}")

        rows = frame.to_dict(orient="records")
        for row in rows:
            filename = _safe_filename(row["filename"])
            stem = Path(filename).stem.casefold()
            if filename in seen_filenames or stem in seen_stems:
                raise ValueError(f"Duplicate image filename across splits: {filename}")
            seen_filenames.add(filename)
            seen_stems.add(stem)
            row["filename"] = filename
        rows_by_split[split] = rows

    return rows_by_split


def _box_labels(
    raw_boxes: object,
    width: int,
    height: int,
    filename: str,
    expected_count: object = None,
) -> str:
    try:
        boxes = json.loads(raw_boxes) if isinstance(raw_boxes, str) else raw_boxes
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid box JSON for {filename}") from exc

    keys = ("xmin", "ymin", "xmax", "ymax")
    if not isinstance(boxes, dict) or any(key not in boxes for key in keys):
        raise ValueError(f"Missing bounding-box coordinates for {filename}")
    coordinates = [boxes[key] for key in keys]
    if any(not isinstance(values, (list, tuple)) for values in coordinates):
        raise ValueError(f"Bounding-box coordinates must be arrays for {filename}")
    if len({len(values) for values in coordinates}) != 1:
        raise ValueError(f"Bounding-box coordinate lengths differ for {filename}")
    if expected_count is not None and not pd.isna(expected_count):
        if int(expected_count) != len(coordinates[0]):
            raise ValueError(f"Lesion count differs from boxes for {filename}")

    labels = []
    for index, values in enumerate(zip(*coordinates)):
        try:
            xmin, ymin, xmax, ymax = (float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Non-numeric box {index} for {filename}") from exc
        if not all(math.isfinite(value) for value in (xmin, ymin, xmax, ymax)):
            raise ValueError(f"Non-finite box {index} for {filename}")
        if not (0 <= xmin < xmax <= width and 0 <= ymin < ymax <= height):
            raise ValueError(f"Out-of-bounds or degenerate box {index} for {filename}")

        center_x = ((xmin + xmax) / 2) / width
        center_y = ((ymin + ymax) / 2) / height
        box_width = (xmax - xmin) / width
        box_height = (ymax - ymin) / height
        labels.append(
            f"0 {center_x:.10f} {center_y:.10f} "
            f"{box_width:.10f} {box_height:.10f}"
        )
    return "\n".join(labels) + ("\n" if labels else "")


def convert_dataset(
    base_dir: Path = BASE_DIR,
    output_dir: Path | None = None,
) -> dict[str, int]:
    """Create a separate YOLO dataset without modifying source images or CSVs."""
    base_dir = Path(base_dir)
    output_dir = Path(output_dir) if output_dir else base_dir / "yolo_dataset_v1"
    if output_dir.exists():
        raise FileExistsError(
            f"Output already exists and will not be overwritten: {output_dir}"
        )

    rows_by_split = _read_splits(base_dir)
    images_dir = base_dir / "images"
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent)
    )
    counts: dict[str, int] = {}

    try:
        for split, rows in rows_by_split.items():
            target_images = staging_dir / "images" / split
            target_labels = staging_dir / "labels" / split
            target_images.mkdir(parents=True)
            target_labels.mkdir(parents=True)

            for row in rows:
                filename = row["filename"]
                source_image = images_dir / filename
                if not source_image.is_file():
                    raise FileNotFoundError(f"Source image not found: {source_image}")

                try:
                    with Image.open(source_image) as image:
                        image.verify()
                    with Image.open(source_image) as image:
                        width, height = image.size
                except (OSError, Image.DecompressionBombError) as exc:
                    raise ValueError(f"Invalid source image: {source_image}") from exc

                labels = _box_labels(
                    row["lesion_boxes"],
                    width,
                    height,
                    filename,
                    row.get("lesion_count"),
                )
                shutil.copy2(source_image, target_images / filename)
                (target_labels / f"{Path(filename).stem}.txt").write_text(
                    labels,
                    encoding="utf-8",
                    newline="\n",
                )
            counts[split] = len(rows)

        data_yaml = {
            "path": str(output_dir.resolve()),
            "train": "images/train",
            "val": "images/validation",
            "test": "images/test",
            "nc": 1,
            "names": ["acne"],
        }
        (staging_dir / "data.yaml").write_text(
            yaml.safe_dump(data_yaml, sort_keys=False),
            encoding="utf-8",
            newline="\n",
        )
        os.rename(staging_dir, output_dir)
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)

    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=BASE_DIR)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    counts = convert_dataset(args.base_dir, args.output_dir)
    print(f"YOLO dataset created at {args.output_dir or args.base_dir / 'yolo_dataset_v1'}")
    for split, count in counts.items():
        print(f"{split}: {count} images and {count} label files")


if __name__ == "__main__":
    main()
