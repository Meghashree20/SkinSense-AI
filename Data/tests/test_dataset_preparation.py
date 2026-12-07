import json
from io import BytesIO

import pandas as pd
import pytest
from PIL import Image

from Data.acne04_dataset_download import _save_image_if_missing, download_dataset
from Data.acne04_dataset_preparation_cleaned import prepare_splits
from Data.acne04_yolo_conversion import convert_dataset


def _create_source_dataset(base_dir):
    image_dir = base_dir / "images"
    image_dir.mkdir(parents=True)
    records = []
    for index in range(14):
        filename = f"image-{index}.jpg"
        Image.new("RGB", (16, 16), color="white").save(image_dir / filename)
        records.append(
            {
                "filename": filename,
                "severity": index % 2,
                "level": index % 2,
                "lesion_count": 0,
                "lesion_boxes": json.dumps(
                    {"xmin": [], "ymin": [], "xmax": [], "ymax": []}
                ),
                "split": "train" if index < 12 else "test",
                "image_path": f"images/{filename}",
            }
        )
    pd.DataFrame(records).to_csv(base_dir / "annotations.csv", index=False)


def test_prepare_splits_generates_disjoint_csvs_and_preserves_them(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _create_source_dataset(base_dir)

    counts = prepare_splits(base_dir)
    split_bytes = {
        split: (base_dir / f"{split}.csv").read_bytes()
        for split in ("train", "validation", "test")
    }

    assert counts == {"train": 9, "validation": 3, "test": 2}
    frames = {
        split: pd.read_csv(base_dir / f"{split}.csv")
        for split in ("train", "validation", "test")
    }
    names = {split: set(frame["filename"]) for split, frame in frames.items()}
    assert names["train"].isdisjoint(names["validation"])
    assert names["train"].isdisjoint(names["test"])
    assert names["validation"].isdisjoint(names["test"])

    assert prepare_splits(base_dir) == counts
    for split, content in split_bytes.items():
        assert (base_dir / f"{split}.csv").read_bytes() == content
    assert convert_dataset(base_dir) == counts
    assert (base_dir / "yolo_dataset_v1" / "data.yaml").is_file()


def test_partial_split_set_is_rejected_without_overwrite(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _create_source_dataset(base_dir)
    train_csv = base_dir / "train.csv"
    train_csv.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="Only some split CSVs exist"):
        prepare_splits(base_dir)

    assert train_csv.read_text(encoding="utf-8") == "existing"
    assert not (base_dir / "validation.csv").exists()
    assert not (base_dir / "test.csv").exists()


def test_existing_images_and_annotations_are_not_downloaded_or_changed(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _create_source_dataset(base_dir)
    annotations = base_dir / "annotations.csv"
    original_annotations = annotations.read_bytes()
    original_image = (base_dir / "images" / "image-0.jpg").read_bytes()

    download_dataset(base_dir)

    assert annotations.read_bytes() == original_annotations
    assert (base_dir / "images" / "image-0.jpg").read_bytes() == original_image


def test_download_saves_exact_source_bytes_without_reencoding(tmp_path):
    source = BytesIO()
    Image.new("RGB", (20, 20), color="blue").save(source, format="JPEG")
    original_bytes = source.getvalue()
    destination = tmp_path / "raw.jpg"

    assert _save_image_if_missing(
        {"bytes": original_bytes, "path": "raw.jpg"},
        destination,
    )
    assert destination.read_bytes() == original_bytes
    assert not _save_image_if_missing(
        {"bytes": b"different contents", "path": "raw.jpg"},
        destination,
    )
    assert destination.read_bytes() == original_bytes
