"""Train and evaluate YOLO11n on the local ACNE04 dataset."""

import argparse
import csv
import json
import math
import platform
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import psutil
import torch
import ultralytics
import yaml
from ultralytics import YOLO


BASE_DIR = Path(__file__).resolve().parents[1] / "ACNE04"
DATASET_DIR = BASE_DIR / "yolo_dataset_v1"
DATA_YAML = DATASET_DIR / "data.yaml"
MODEL_OUTPUT_DIR = BASE_DIR / "model_outputs"
MODEL_NAME = "yolo11n.pt"
IMAGE_SIZE = 640
PATIENCE = 10
WORKERS = 0
DEVICE = "cpu"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run one CPU epoch on 5%% of training data; do not run full training.",
    )
    mode.add_argument(
        "--full-training",
        action="store_true",
        help="Run the planned CPU training and final evaluations.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume the existing full-training run from its last.pt checkpoint.",
    )
    args = parser.parse_args()
    if args.resume and not args.full_training:
        parser.error("--resume can only be used with --full-training.")
    return args


def validate_dataset() -> dict:
    if not DATA_YAML.is_file():
        raise FileNotFoundError(f"Dataset YAML not found: {DATA_YAML}")

    config = yaml.safe_load(DATA_YAML.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"Invalid dataset configuration: {DATA_YAML}")
    if config.get("nc") != 1 or config.get("names") != ["acne"]:
        raise ValueError("Expected one dataset class named 'acne'.")

    configured_root = Path(config.get("path", DATA_YAML.parent))
    dataset_root = (
        configured_root
        if configured_root.is_absolute()
        else (DATA_YAML.parent / configured_root).resolve()
    )
    if not dataset_root.is_dir():
        raise FileNotFoundError(f"Dataset root not found: {dataset_root}")

    split_paths = {
        "train": config.get("train"),
        "validation": config.get("val"),
        "test": config.get("test"),
    }
    counts = {}
    for split, relative_path in split_paths.items():
        if not relative_path:
            raise ValueError(f"Missing {split} path in {DATA_YAML}")
        image_dir = (dataset_root / relative_path).resolve()
        label_dir = DATASET_DIR / "labels" / split
        if not image_dir.is_dir():
            raise FileNotFoundError(f"{split} image directory not found: {image_dir}")
        if not label_dir.is_dir():
            raise FileNotFoundError(f"{split} label directory not found: {label_dir}")

        images = {
            path.stem.casefold(): path
            for path in image_dir.iterdir()
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        }
        labels = {
            path.stem.casefold(): path
            for path in label_dir.glob("*.txt")
        }
        if not images:
            raise ValueError(f"No images found in {image_dir}")
        if images.keys() != labels.keys():
            missing_labels = sorted(images.keys() - labels.keys())
            missing_images = sorted(labels.keys() - images.keys())
            raise ValueError(
                f"{split} image/label mismatch; missing labels={missing_labels[:5]}, "
                f"missing images={missing_images[:5]}"
            )

        for stem, label_path in labels.items():
            for line_number, line in enumerate(
                label_path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                fields = line.split()
                if len(fields) != 5:
                    raise ValueError(
                        f"Invalid YOLO label {label_path}:{line_number}; expected 5 fields."
                    )
                try:
                    class_id, center_x, center_y, width, height = map(float, fields)
                except ValueError as exc:
                    raise ValueError(
                        f"Non-numeric YOLO label {label_path}:{line_number}."
                    ) from exc
                values = (center_x, center_y, width, height)
                if class_id != 0 or not all(math.isfinite(value) for value in values):
                    raise ValueError(
                        f"Invalid class or non-finite YOLO label "
                        f"{label_path}:{line_number}."
                    )
                if not (
                    0 <= center_x <= 1
                    and 0 <= center_y <= 1
                    and 0 < width <= 1
                    and 0 < height <= 1
                    and center_x - width / 2 >= -1e-8
                    and center_y - height / 2 >= -1e-8
                    and center_x + width / 2 <= 1 + 1e-8
                    and center_y + height / 2 <= 1 + 1e-8
                ):
                    raise ValueError(
                        f"Out-of-range YOLO label {label_path}:{line_number}."
                    )
        counts[split] = len(images)
        print(f"{split}: {len(images)} images, {len(labels)} matching labels")

    print(f"Dataset YAML: {DATA_YAML}")
    print(f"Dataset root: {dataset_root}")
    return config


def _record_training_metrics(
    model: YOLO,
) -> tuple[list[float], threading.Event, threading.Thread, dict[str, int]]:
    epoch_seconds = []
    current_epoch = {}
    stop_monitor = threading.Event()
    process = psutil.Process()
    memory = {
        "peak_process_rss_bytes": process.memory_info().rss,
        "minimum_system_available_bytes": psutil.virtual_memory().available,
    }

    def on_epoch_start(trainer) -> None:
        current_epoch["started"] = time.perf_counter()

    def on_epoch_end(trainer) -> None:
        started = current_epoch.pop("started", None)
        if started is not None:
            epoch_seconds.append(time.perf_counter() - started)

    def monitor_memory() -> None:
        while not stop_monitor.wait(1):
            memory["peak_process_rss_bytes"] = max(
                memory["peak_process_rss_bytes"],
                process.memory_info().rss,
            )
            memory["minimum_system_available_bytes"] = min(
                memory["minimum_system_available_bytes"],
                psutil.virtual_memory().available,
            )

    model.add_callback("on_train_epoch_start", on_epoch_start)
    model.add_callback("on_train_epoch_end", on_epoch_end)
    monitor_thread = threading.Thread(target=monitor_memory, daemon=True)
    monitor_thread.start()
    return epoch_seconds, stop_monitor, monitor_thread, memory


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _metric_report(results) -> dict:
    return {
        "precision": float(results.box.mp),
        "recall": float(results.box.mr),
        "map50": float(results.box.map50),
        "map50_95": float(results.box.map),
    }


def _normalized_boxes(path: Path, predictions: bool = False) -> list[tuple]:
    if not path.is_file():
        return []
    boxes = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        fields = line.split()
        expected_fields = {5, 6} if predictions else {5}
        if len(fields) not in expected_fields:
            raise ValueError(f"Invalid box format in {path}:{line_number}")
        values = tuple(map(float, fields))
        class_id, center_x, center_y, width, height = values[:5]
        confidence = values[5] if predictions and len(values) == 6 else 1.0
        if (
            class_id != 0
            or not all(math.isfinite(value) for value in values)
            or not 0 <= confidence <= 1
        ):
            raise ValueError(f"Invalid class, coordinate, or confidence in {path}:{line_number}")
        boxes.append((center_x, center_y, width, height, confidence))
    return boxes


def _box_iou(first: tuple, second: tuple) -> float:
    ax1, ay1 = first[0] - first[2] / 2, first[1] - first[3] / 2
    ax2, ay2 = first[0] + first[2] / 2, first[1] + first[3] / 2
    bx1, by1 = second[0] - second[2] / 2, second[1] - second[3] / 2
    bx2, by2 = second[0] + second[2] / 2, second[1] + second[3] / 2
    intersection = max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(
        0.0, min(ay2, by2) - max(ay1, by1)
    )
    union = first[2] * first[3] + second[2] * second[3] - intersection
    return intersection / union if union > 0 else 0.0


def _analyze_validation_errors(
    image_dir: Path,
    ground_truth_dir: Path,
    prediction_dir: Path,
    output_dir: Path,
    confidence_threshold: float = 0.25,
    iou_threshold: float = 0.5,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "validation_error_analysis.csv"
    records = []
    image_paths = sorted(
        path for path in image_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )

    for image_path in image_paths:
        ground_truth = _normalized_boxes(
            ground_truth_dir / f"{image_path.stem}.txt"
        )
        predictions = [
            box
            for box in _normalized_boxes(
                prediction_dir / f"{image_path.stem}.txt",
                predictions=True,
            )
            if box[4] >= confidence_threshold
        ]
        matched_ground_truth = set()
        true_positives = 0
        false_positives = 0
        for prediction in sorted(predictions, key=lambda box: box[4], reverse=True):
            candidates = [
                (_box_iou(prediction, truth), index)
                for index, truth in enumerate(ground_truth)
                if index not in matched_ground_truth
            ]
            best_iou, best_index = max(candidates, default=(0.0, -1))
            if best_iou >= iou_threshold:
                matched_ground_truth.add(best_index)
                true_positives += 1
            else:
                false_positives += 1
        false_negatives = len(ground_truth) - true_positives
        records.append(
            {
                "image": image_path.name,
                "true_positives": true_positives,
                "false_positives": false_positives,
                "false_negatives": false_negatives,
                "confidence_threshold": confidence_threshold,
                "iou_threshold": iou_threshold,
            }
        )

    with report_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)

    overlay_dir = output_dir / "validation_overlays"
    overlay_dir.mkdir(exist_ok=True)
    for record in records[:8]:
        image_path = image_dir / record["image"]
        image = cv2.imread(str(image_path))
        if image is None:
            raise ValueError(f"OpenCV could not read image: {image_path}")
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        height, width = image.shape[:2]
        for box, color in (
            (_normalized_boxes(ground_truth_dir / f"{image_path.stem}.txt"), (0, 255, 0)),
            (
                [
                    item
                    for item in _normalized_boxes(
                        prediction_dir / f"{image_path.stem}.txt",
                        predictions=True,
                    )
                    if item[4] >= confidence_threshold
                ],
                (255, 0, 0),
            ),
        ):
            for center_x, center_y, box_width, box_height, confidence in box:
                x1 = int((center_x - box_width / 2) * width)
                y1 = int((center_y - box_height / 2) * height)
                x2 = int((center_x + box_width / 2) * width)
                y2 = int((center_y + box_height / 2) * height)
                cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
        plt.figure(figsize=(8, 8))
        plt.imshow(image)
        plt.title(
            f"{record['image']} | TP {record['true_positives']} "
            f"FP {record['false_positives']} FN {record['false_negatives']}"
        )
        plt.axis("off")
        plt.tight_layout()
        plt.savefig(overlay_dir / f"{image_path.stem}.png")
        plt.close()

    return report_path


def _metadata(args: argparse.Namespace) -> dict:
    return {
        "mode": "smoke_test" if args.smoke_test else "full_training",
        "model": MODEL_NAME,
        "dataset_yaml": str(DATA_YAML.resolve()),
        "epochs": 1 if args.smoke_test else 30,
        "fraction": 0.05 if args.smoke_test else 1.0,
        "image_size": IMAGE_SIZE,
        "batch": 2 if args.smoke_test else 4,
        "workers": WORKERS,
        "patience": PATIENCE,
        "device": DEVICE,
        "cache": False,
        "seed": 42,
        "ultralytics": ultralytics.__version__,
        "torch": torch.__version__,
        "torchvision": __import__("torchvision").__version__,
        "cuda_available": torch.cuda.is_available(),
        "python": platform.python_version(),
        "platform": platform.platform(),
    }


def _check_smoke_prediction(
    model: YOLO,
    validation_dir: Path,
    output_dir: Path,
) -> dict:
    validation_images = sorted(
        path for path in validation_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )
    if not validation_images:
        raise ValueError("No validation image available for smoke prediction.")
    image_path = validation_images[0]
    predictions = model.predict(
        source=str(image_path),
        imgsz=IMAGE_SIZE,
        device=DEVICE,
        save=True,
        project=str(output_dir),
        name="smoke_prediction",
        exist_ok=False,
    )
    if not predictions:
        raise RuntimeError("Smoke prediction returned no result.")

    boxes = predictions[0].boxes
    if boxes is None:
        raise RuntimeError("Smoke prediction did not return bounding-box results.")
    xyxy = boxes.xyxy.cpu().numpy()
    confidence = boxes.conf.cpu().numpy()
    from PIL import Image

    with Image.open(image_path) as image:
        width, height = image.size
    if len(xyxy) != len(confidence):
        raise RuntimeError("Prediction boxes and confidence values do not align.")
    if len(xyxy) and (
        not ((xyxy[:, 0] >= 0).all() and (xyxy[:, 1] >= 0).all())
        or not ((xyxy[:, 2] <= width).all() and (xyxy[:, 3] <= height).all())
        or not ((confidence >= 0).all() and (confidence <= 1).all())
    ):
        raise RuntimeError("Smoke prediction returned invalid boxes or confidence.")

    saved_dir = Path(predictions[0].save_dir)
    saved_image = saved_dir / image_path.name
    if not saved_image.is_file():
        raise FileNotFoundError(f"Smoke prediction image was not saved: {saved_image}")
    return {
        "source_image": str(image_path),
        "saved_prediction": str(saved_image),
        "detections": int(len(xyxy)),
        "confidences": confidence.tolist(),
        "bounding_boxes_xyxy": xyxy.tolist(),
    }


def main() -> None:
    args = parse_args()
    validate_dataset()
    MODEL_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.smoke_test:
        training_project = MODEL_OUTPUT_DIR / "smoke_test"
        run_name = f"yolo11n_cpu_{datetime.now():%Y%m%d_%H%M%S}"
        epochs = 1
        batch_size = 2
        fraction = 0.05
    else:
        training_project = MODEL_OUTPUT_DIR
        run_name = "yolo11n_acne_cpu"
        epochs = 30
        batch_size = 4
        fraction = 1.0
        if args.resume:
            resume_checkpoint = (
                training_project / run_name / "weights" / "last.pt"
            )
            if not resume_checkpoint.is_file():
                raise FileNotFoundError(
                    f"Cannot resume; last checkpoint was not found: {resume_checkpoint}"
                )
        elif (training_project / run_name).exists():
            raise FileExistsError(
                f"Training output already exists: {training_project / run_name}"
            )
        else:
            resume_checkpoint = None

    print(f"Ultralytics: {ultralytics.__version__}")
    print(f"PyTorch: {torch.__version__}; CUDA available: {torch.cuda.is_available()}")
    print(f"Device: {DEVICE}; batch: {batch_size}; epochs: {epochs}; fraction: {fraction}")
    if not args.smoke_test and args.resume:
        print(f"Resuming from checkpoint: {resume_checkpoint}")
    else:
        print("Pretrained checkpoint: yolo11n.pt (downloaded by Ultralytics if not cached)")

    model = YOLO(str(resume_checkpoint) if not args.smoke_test and args.resume else MODEL_NAME)
    epoch_seconds, stop_monitor, monitor_thread, memory = _record_training_metrics(model)
    training_started = time.perf_counter()
    try:
        results = model.train(
            data=str(DATA_YAML),
            epochs=epochs,
            imgsz=IMAGE_SIZE,
            batch=batch_size,
            device=DEVICE,
            workers=WORKERS,
            cache=False,
            amp=False,
            patience=PATIENCE,
            fraction=fraction,
            seed=42,
            deterministic=True,
            project=str(training_project),
            name=run_name,
            plots=True,
            save=True,
            save_period=5,
            exist_ok=False,
            val=True,
            resume=str(resume_checkpoint) if not args.smoke_test and args.resume else False,
        )
    finally:
        training_seconds = time.perf_counter() - training_started
        stop_monitor.set()
        monitor_thread.join()
        memory["peak_process_rss_bytes"] = max(
            memory["peak_process_rss_bytes"],
            psutil.Process().memory_info().rss,
        )
        memory["minimum_system_available_bytes"] = min(
            memory["minimum_system_available_bytes"],
            psutil.virtual_memory().available,
        )

    run_dir = Path(results.save_dir)
    best_model_path = run_dir / "weights" / "best.pt"
    last_model_path = run_dir / "weights" / "last.pt"
    if not best_model_path.is_file():
        raise FileNotFoundError(f"Best checkpoint was not saved: {best_model_path}")
    if not last_model_path.is_file():
        raise FileNotFoundError(f"Last checkpoint was not saved: {last_model_path}")

    metadata = _metadata(args)
    metadata.update(
        {
            "run_dir": str(run_dir),
            "resumed_from": str(resume_checkpoint) if not args.smoke_test and args.resume else None,
            "best_checkpoint": str(best_model_path),
            "last_checkpoint": str(last_model_path),
            "training_wall_seconds": training_seconds,
            "epoch_seconds": epoch_seconds,
            "peak_process_rss_bytes": memory["peak_process_rss_bytes"],
            "minimum_system_available_bytes": memory[
                "minimum_system_available_bytes"
            ],
        }
    )
    _write_json(run_dir / "run_metadata.json", metadata)
    print(f"Training wall time: {training_seconds:.1f} seconds")
    print(f"Epoch duration(s): {[round(value, 1) for value in epoch_seconds]}")
    print(
        "Peak process memory: "
        f"{memory['peak_process_rss_bytes'] / (1024 ** 3):.2f} GiB"
    )
    print(f"Best model: {best_model_path}")
    print(f"Last model: {last_model_path}")

    best_model = YOLO(str(best_model_path))
    print("Best checkpoint loaded successfully.")

    if args.smoke_test:
        smoke_report = _check_smoke_prediction(
            best_model,
            DATASET_DIR / "images" / "validation",
            run_dir,
        )
        _write_json(run_dir / "smoke_test_report.json", smoke_report)
        print(f"Smoke prediction saved: {smoke_report['saved_prediction']}")
        print(f"Smoke detections: {smoke_report['detections']}")
        print("Smoke test complete; full training was not started.")
        return

    validation_results = best_model.val(
        data=str(DATA_YAML),
        split="val",
        imgsz=IMAGE_SIZE,
        batch=batch_size,
        device=DEVICE,
        workers=WORKERS,
        plots=True,
        project=str(run_dir),
        name="validation_evaluation",
        exist_ok=False,
    )
    print("Validation metrics:", _metric_report(validation_results))

    validation_dir = DATASET_DIR / "images" / "validation"
    validation_predictions = best_model.predict(
        source=str(validation_dir),
        imgsz=IMAGE_SIZE,
        conf=0.25,
        device=DEVICE,
        save=True,
        save_txt=True,
        save_conf=True,
        project=str(run_dir / "error_analysis"),
        name="validation_predictions",
        exist_ok=False,
    )
    if len(validation_predictions) != 206:
        raise RuntimeError(
            "Validation prediction count mismatch: "
            f"expected 206, got {len(validation_predictions)}"
        )
    error_report = _analyze_validation_errors(
        validation_dir,
        DATASET_DIR / "labels" / "validation",
        run_dir / "error_analysis" / "validation_predictions" / "labels",
        run_dir / "error_analysis",
    )
    print(f"Validation false-positive/false-negative report: {error_report}")

    test_results = best_model.val(
        data=str(DATA_YAML),
        split="test",
        imgsz=IMAGE_SIZE,
        batch=batch_size,
        device=DEVICE,
        workers=WORKERS,
        plots=True,
        project=str(run_dir),
        name="test_evaluation",
        exist_ok=False,
    )
    print("Independent test metrics:", _metric_report(test_results))

    test_predictions = best_model.predict(
        source=str(DATASET_DIR / "images" / "test"),
        imgsz=IMAGE_SIZE,
        conf=0.25,
        device=DEVICE,
        save=True,
        save_txt=True,
        save_conf=True,
        project=str(run_dir),
        name="test_predictions",
        exist_ok=False,
    )
    if len(test_predictions) != 292:
        raise RuntimeError(
            f"Test prediction count mismatch: expected 292, got {len(test_predictions)}"
        )

    report = {
        "configuration": metadata,
        "training_metrics_csv": str(run_dir / "results.csv"),
        "validation": _metric_report(validation_results),
        "test": _metric_report(test_results),
        "validation_error_analysis": str(error_report),
        "validation_predictions": str(
            run_dir / "error_analysis" / "validation_predictions"
        ),
        "test_predictions": str(run_dir / "test_predictions"),
    }
    _write_json(run_dir / "evaluation_report.json", report)
    print(f"Evaluation report: {run_dir / 'evaluation_report.json'}")
    print("Full training and evaluation completed.")


if __name__ == "__main__":
    main()