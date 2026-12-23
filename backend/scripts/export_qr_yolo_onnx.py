"""Export a trained YOLOv8/YOLO11 QR-detection model to ONNX for CertifyX.

Run this OUTSIDE the backend environment (ultralytics pulls in its own OpenCV
and does not belong in requirements.txt). Example, in a separate venv:

    pip install ultralytics
    python export_qr_yolo_onnx.py --weights best.pt --out C:/models/qr_yolo.onnx

No pretrained QR weights ship with this repo. Train or download a one-class
(or multi-class) QR detector first. The .onnx file is large and gitignored
(*.onnx): keep it outside the repository, then point the backend at it with
QR_YOLO_ONNX in backend/.env (see .env.example).
"""

import argparse
import os
import shutil
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--weights", required=True, help="trained .pt file")
    parser.add_argument("--out", required=True, help="destination .onnx path (outside the repo)")
    parser.add_argument("--imgsz", type=int, default=640)
    args = parser.parse_args()

    if not os.path.isfile(args.weights):
        print("weights file not found:", args.weights)
        return 1
    out = os.path.abspath(args.out)
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if os.path.commonpath([out, repo]) == repo:
        print("Refusing to write inside the repository; choose a path outside it.")
        return 1
    try:
        from ultralytics import YOLO
    except ImportError:
        print("ultralytics is not installed. Run: pip install ultralytics (in a separate venv)")
        return 1

    # opset 12, static shape, no NMS: the format QREngine's decoder expects
    exported = YOLO(args.weights).export(format="onnx", imgsz=args.imgsz,
                                         opset=12, simplify=True, dynamic=False, nms=False)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    shutil.move(str(exported), out)
    print("Wrote", out)
    print("Then set in backend/.env:  QR_YOLO_ONNX=" + out.replace("\\", "/"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
