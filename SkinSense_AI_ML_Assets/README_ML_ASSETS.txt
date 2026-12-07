SkinSense AI - ML Assets

Project: SkinSense AI - An Intelligent Skin Analysis
and Personalized Skincare Recommendation System

Model:
YOLO11n Acne Detection Model

Dataset:
ACNE04

Detection Class:
acne (single class)

Framework:
Ultralytics YOLO

Training Device:
CPU

Assets:
- best.pt: Best available model checkpoint
- last.pt: Latest available model checkpoint
- epoch5.pt: Epoch 5 checkpoint
- epoch10.pt: Epoch 10 checkpoint
- results.csv: Training and validation metrics
- resume_console.log: Training execution log

Training Status:
The available results.csv contains completed epochs 1-12.
The log shows epoch 13 was in progress when training stopped.
Do not consider the configured 30 epochs completed.

Limitations:
This model detects acne only.
It is not a medically validated diagnostic system.
Detection results should not be interpreted as clinical acne severity.

Purpose:
These assets are maintained for model integration,
testing, evaluation, and future training.
