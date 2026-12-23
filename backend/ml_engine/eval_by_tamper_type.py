"""
Evaluate cnn_tamper_model.pt broken down by tamper_type, using labels_merged.csv.

This tells us WHERE the model's accuracy ceiling is coming from: if
visual tamper types (splice, font_mismatch, misalignment) score high
but semantic ones (arithmetic, serial_mismatch) score near-random, that
confirms the CNN is working as well as it can -- those two types need
to be caught by OCR/portal-verification instead, not the CNN.

Usage:
    python eval_by_tamper_type.py --data dataset --labels labels_merged.csv --model cnn_tamper_model.pt

Expects:
    - dataset/genuine/*.jpg, dataset/tampered/*.jpg  (same folder used for training)
    - labels_merged.csv with one header and rows matching the dataset files.

Requires: torch, torchvision, pandas  (pip install pandas --break-system-packages)
"""

import argparse
import os
from collections import defaultdict

import pandas as pd
import torch
from PIL import Image
from torchvision import transforms, models
import torch.nn as nn


def build_model(num_classes: int = 2) -> nn.Module:
    model = models.mobilenet_v3_small(weights=None)
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)
    return model


def main(data_dir: str, labels_csv: str, model_path: str):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    checkpoint = torch.load(model_path, map_location=device)
    classes = checkpoint["classes"]  # e.g. ['genuine', 'tampered']
    class_to_idx = {c: i for i, c in enumerate(classes)}

    model = build_model(num_classes=len(classes))
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device)
    model.eval()

    tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    df = pd.read_csv(labels_csv)

    # Track correct/total per tamper_type, and overall.
    correct_by_type = defaultdict(int)
    total_by_type = defaultdict(int)
    missing = 0

    with torch.no_grad():
        for _, row in df.iterrows():
            fname = row["filename"]
            csv_label = row["label"]  # csv may say 'genuine'/'forged' -- folders are 'genuine'/'tampered'
            true_label = "tampered" if csv_label in ("forged", "tampered") else "genuine"
            tamper_type = row.get("tamper_type", "none")

            img_path = os.path.join(data_dir, true_label, fname)
            if not os.path.exists(img_path):
                missing += 1
                continue

            img = Image.open(img_path).convert("RGB")
            x = tf(img).unsqueeze(0).to(device)
            pred_idx = model(x).argmax(dim=1).item()
            pred_label = classes[pred_idx]

            key = tamper_type if true_label == "tampered" else "genuine"
            total_by_type[key] += 1
            if pred_label == true_label:
                correct_by_type[key] += 1

    print(f"\n{'Tamper type':<20} {'Accuracy':<12} {'Count'}")
    print("-" * 45)
    for key in sorted(total_by_type.keys()):
        acc = correct_by_type[key] / total_by_type[key]
        print(f"{key:<20} {acc:<12.3f} {total_by_type[key]}")

    if missing:
        print(f"\nNote: {missing} rows in labels.csv had no matching image file (skipped).")

    total_correct = sum(correct_by_type.values())
    total_all = sum(total_by_type.values())
    print(f"\nOverall accuracy: {total_correct/total_all:.3f}  ({total_correct}/{total_all})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="Dataset folder with genuine/ and tampered/ subfolders")
    ap.add_argument("--labels", required=True, help="Path to merged labels.csv")
    ap.add_argument("--model", default="cnn_tamper_model.pt")
    args = ap.parse_args()
    main(args.data, args.labels, args.model)
