import json
from pathlib import Path

import pandas as pd
import pytest
import yaml
from PIL import Image

from Data.acne04_yolo_conversion import convert_dataset


def _write_fixture(base_dir: Path, boxes: dict | None = None) -> dict[str, bytes]:
    image_dir = base_dir / "images"
    image_dir.mkdir(parents=True)
    annotations = json.dumps(
        boxes
        if boxes is not None
        else {"xmin": [10], "ymin": [20], "xmax": [30], "ymax": [60]}
    )
    originals = {}
    for split in ("train", "validation", "test"):
        filename = f"{split}.jpg"
        image_path = image_dir / filename
        Image.new("RGB", (100, 100), color="white").save(image_path, format="JPEG")
        originals[filename] = image_path.read_bytes()
        pd.DataFrame(
            [
                {
                    "filename": filename,
                    "lesion_boxes": annotations,
                    "lesion_count": len(boxes["xmin"]) if boxes is not None else 1,
                }
            ]
        ).to_csv(base_dir / f"{split}.csv", index=False)
    return originals


def test_conversion_writes_normalized_labels_and_copies_original(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    original_images = _write_fixture(base_dir)

    counts = convert_dataset(base_dir)

    output_dir = base_dir / "yolo_dataset_v1"
    assert counts == {"train": 1, "validation": 1, "test": 1}
    assert (output_dir / "data.yaml").is_file()
    config = yaml.safe_load((output_dir / "data.yaml").read_text(encoding="utf-8"))
    assert Path(config["path"]).resolve() == output_dir.resolve()
    assert config["val"] == "images/validation"
    assert config["nc"] == 1
    assert config["names"] == ["acne"]

    expected_label = "0 0.2000000000 0.4000000000 0.2000000000 0.4000000000\n"
    for split in ("train", "validation", "test"):
        filename = f"{split}.jpg"
        assert (output_dir / "images" / split / filename).read_bytes() == original_images[filename]
        assert (output_dir / "labels" / split / f"{split}.txt").read_text() == expected_label
        assert (base_dir / "images" / filename).read_bytes() == original_images[filename]


def test_empty_boxes_create_empty_label_file(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _write_fixture(
        base_dir,
        {"xmin": [], "ymin": [], "xmax": [], "ymax": []},
    )

    convert_dataset(base_dir)

    label = base_dir / "yolo_dataset_v1" / "labels" / "train" / "train.txt"
    assert label.read_text(encoding="utf-8") == ""


def test_invalid_box_fails_without_publishing_partial_dataset(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _write_fixture(
        base_dir,
        {"xmin": [90], "ymin": [20], "xmax": [110], "ymax": [60]},
    )

    with pytest.raises(ValueError, match="Out-of-bounds"):
        convert_dataset(base_dir)

    assert not (base_dir / "yolo_dataset_v1").exists()
    assert (base_dir / "images" / "train.jpg").is_file()


def test_existing_output_is_not_overwritten(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _write_fixture(base_dir)
    output_dir = base_dir / "yolo_dataset_v1"
    output_dir.mkdir()
    marker = output_dir / "keep.txt"
    marker.write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError, match="will not be overwritten"):
        convert_dataset(base_dir)

    assert marker.read_text(encoding="utf-8") == "preserve"


def test_duplicate_filenames_across_splits_are_rejected(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _write_fixture(base_dir)
    pd.DataFrame([{"filename": "train.jpg", "lesion_boxes": "{}"}]).to_csv(
        base_dir / "test.csv", index=False
    )

    with pytest.raises(ValueError, match="Duplicate image filename"):
        convert_dataset(base_dir)


def test_lesion_count_must_match_box_count(tmp_path):
    base_dir = tmp_path / "ACNE04"
    base_dir.mkdir()
    _write_fixture(base_dir)
    train_csv = pd.read_csv(base_dir / "train.csv")
    train_csv.loc[0, "lesion_count"] = 2
    train_csv.to_csv(base_dir / "train.csv", index=False)

    with pytest.raises(ValueError, match="Lesion count differs"):
        convert_dataset(base_dir)
