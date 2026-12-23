"""Train an ELA + MobileNetV3-Small tamper classifier and export it to ONNX (opset 12).

Run in the Python 3.11 training venv:
    python scripts/train_tamper_cnn.py --data-dir C:\\...\\tamper-training\\nptel \
        --onnx-out C:\\models\\tamper_nptel.onnx --doc-type nptel

The ONNX model takes ELA maps (N,3,224,224 float32 in [0,1]) and returns one logit;
the backend applies the sigmoid. A sidecar <model>.json records metrics and threshold.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app.core.tamper_onnx import ela_map  # noqa: E402


def load_split(data_dir, split, cache_dir, mode="ela90", size=224, limit=0):
    cache = os.path.join(cache_dir, "%s_%d_%s.npz" % (mode, size, split))
    with open(os.path.join(data_dir, "manifest.csv"), newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["split"] == split]
    if limit:  # smoke runs: a balanced slice
        rows = rows[::max(1, len(rows) // limit)][:limit]
        cache = cache + ".smoke"
    if not limit and os.path.isfile(cache):
        z = np.load(cache)
        if len(z["y"]) == len(rows):
            return z["x"], z["y"], z["comp"], rows
    xs = []
    for r in rows:
        img = cv2.imdecode(np.fromfile(os.path.join(data_dir, r["path"]), np.uint8), cv2.IMREAD_COLOR)
        xs.append(ela_map(img, size, mode))
    x = np.stack(xs).astype(np.float16)
    y = np.array([int(r["label"]) for r in rows], np.int64)
    comp = np.array([int(r["compressed_authentic"]) for r in rows], np.int64)
    if not limit:
        os.makedirs(cache_dir, exist_ok=True)
        np.savez(cache, x=x, y=y, comp=comp)
    return x, y, comp, rows


def roc_auc(y, s):
    order = np.argsort(s)
    ranks = np.empty(len(s)); ranks[order] = np.arange(1, len(s) + 1)
    # average ranks for ties
    for v in np.unique(s):
        m = s == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / max(1, n1 * n0))


def pr_auc(y, s):
    order = np.argsort(-s); y = y[order]
    tp = np.cumsum(y == 1); prec = tp / np.arange(1, len(y) + 1)
    return float((prec * (y == 1)).sum() / max(1, (y == 1).sum()))


def recall_at_fpr(y, p, max_fpr=0.05):
    neg = np.sort(p[y == 0])
    if len(neg) == 0:
        return 0.0
    thr = neg[min(len(neg) - 1, int(np.ceil(len(neg) * (1 - max_fpr))) - 1)]
    return float((p[y == 1] > thr).mean())


def metrics(y, p, comp, thr=0.5):
    pred = (p >= thr).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum()); fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum()); tn = int(((pred == 0) & (y == 0)).sum())
    prec = tp / max(1, tp + fp); rec = tp / max(1, tp + fn)
    cm = comp == 1
    return {
        "accuracy": (tp + tn) / max(1, len(y)), "roc_auc": roc_auc(y, p),
        "precision": prec, "recall": rec, "f1": 2 * prec * rec / max(1e-9, prec + rec),
        "fpr": fp / max(1, fp + tn),
        "fpr_compressed_authentic": float((pred[cm] == 1).mean()) if cm.any() else None,
        "pr_auc": pr_auc(y, p), "recall_at_fpr5": recall_at_fpr(y, p, 0.05),
        "n": int(len(y)), "n_compressed_authentic": int(cm.sum()), "threshold": thr,
    }


def pick_threshold(y, p, comp, max_fprs=(0.05, 0.10, 0.20)):
    """Highest-F1 threshold with authentic FPR <= 5% (else 10%, 20%); conservative by design."""
    for max_fpr in max_fprs:
        best, best_f1 = None, -1.0
        for t in np.linspace(0.02, 0.98, 97):
            m = metrics(y, p, comp, float(t))
            if m["fpr"] <= max_fpr and m["recall"] > 0 and m["f1"] > best_f1:
                best, best_f1 = float(t), m["f1"]
        if best is not None:
            return best
    return 0.5


def build_model(pretrained, dropout=0.2):
    import torch.nn as nn
    from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights
    weights = None
    if pretrained:
        try:
            weights = MobileNet_V3_Small_Weights.IMAGENET1K_V1
            net = mobilenet_v3_small(weights=weights)
            print("using ImageNet weights")
        except Exception as exc:  # offline
            print("pretrained weights unavailable (%s); training from scratch" % type(exc).__name__)
            net = mobilenet_v3_small(weights=None)
    else:
        net = mobilenet_v3_small(weights=None)
    net.classifier[2].p = dropout
    net.classifier[-1] = nn.Linear(net.classifier[-1].in_features, 1)
    return net


def main(argv=None):
    import torch
    import torch.nn as nn
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", required=True)
    p.add_argument("--onnx-out", required=True)
    p.add_argument("--doc-type", required=True, choices=["nptel", "hsc"])
    p.add_argument("--epochs", type=int, default=15)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--patience", type=int, default=5)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-pretrained", action="store_true")
    p.add_argument("--features", default="ela90", choices=["ela90", "mq", "hp"])
    p.add_argument("--size", type=int, default=224)
    p.add_argument("--weight-decay", type=float, default=1e-2)
    p.add_argument("--label-smoothing", type=float, default=0.0)
    p.add_argument("--dropout", type=float, default=0.2)
    p.add_argument("--smoke", action="store_true", help="tiny quick run to check the pipeline end to end")
    a = p.parse_args(argv)

    torch.manual_seed(a.seed); np.random.seed(a.seed); torch.set_num_threads(a.threads)
    cache = os.path.join(a.data_dir, "cache")
    lim = 48 if a.smoke else 0
    if a.smoke:
        a.epochs = 2
    xtr, ytr, ctr, _ = load_split(a.data_dir, "train", cache, a.features, a.size, lim)
    xva, yva, cva, _ = load_split(a.data_dir, "val", cache, a.features, a.size, lim)
    print("train %s val %s (compressed authentic val: %d)" % (xtr.shape, xva.shape, int(cva.sum())))

    net = build_model(not a.no_pretrained, a.dropout)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=a.weight_decay)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)
    loss_fn = nn.BCEWithLogitsLoss()
    mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)  # ELA maps use the standard ImageNet norm
    std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)

    class Wrapped(nn.Module):  # normalisation lives inside the exported graph
        def __init__(self, m):
            super().__init__(); self.m = m
        def forward(self, x):
            return self.m((x - mean) / std)

    model = Wrapped(net)

    def predict(x):
        model.eval(); out = []
        with torch.no_grad():
            for i in range(0, len(x), 64):
                out.append(torch.sigmoid(model(torch.from_numpy(x[i:i + 64].astype(np.float32)))).numpy().ravel())
        return np.concatenate(out)

    best_auc, best_state, bad, history = -1.0, None, 0, []
    for ep in range(a.epochs):
        model.train(); t0 = time.time()
        perm = np.random.permutation(len(xtr)); total = 0.0
        for i in range(0, len(perm), a.batch):
            idx = perm[i:i + a.batch]
            xb = torch.from_numpy(xtr[idx].astype(np.float32))
            if np.random.rand() < 0.5:  # light intensity jitter only; never flips (layout matters)
                xb = torch.clamp(xb * float(np.random.uniform(0.85, 1.15)), 0, 1)
            yb = torch.from_numpy(ytr[idx].astype(np.float32)).view(-1, 1)
            yb = yb * (1 - a.label_smoothing) + a.label_smoothing / 2.0
            opt.zero_grad(); loss = loss_fn(model(xb), yb); loss.backward(); opt.step()
            total += float(loss.detach()) * len(idx)
        sched.step()
        pv = predict(xva); m = metrics(yva, pv, cva)
        history.append({"epoch": ep + 1, "train_loss": total / len(xtr), **{k: m[k] for k in ("roc_auc", "f1", "accuracy")}})
        print("epoch %2d loss %.4f val auc %.3f f1 %.3f acc %.3f (%.0fs)" % (
            ep + 1, total / len(xtr), m["roc_auc"], m["f1"], m["accuracy"], time.time() - t0))
        if m["roc_auc"] > best_auc:
            best_auc, bad = m["roc_auc"], 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= a.patience:
                print("early stop"); break

    model.load_state_dict(best_state)
    pv = predict(xva)
    thr = pick_threshold(yva, pv, cva)
    final = metrics(yva, pv, cva, thr)
    default = metrics(yva, pv, cva, 0.5)
    print("val @0.5:", json.dumps(default)); print("val @%.2f:" % thr, json.dumps(final))

    # ---- export ----
    model.eval()
    os.makedirs(os.path.dirname(os.path.abspath(a.onnx_out)), exist_ok=True)
    dummy = torch.zeros(1, 3, a.size, a.size)
    kwargs = dict(input_names=["ela"], output_names=["logit"], opset_version=12,
                  dynamic_axes={"ela": {0: "batch"}, "logit": {0: "batch"}})
    try:
        torch.onnx.export(model, dummy, a.onnx_out, dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(model, dummy, a.onnx_out, **kwargs)
    import onnx
    om = onnx.load(a.onnx_out, load_external_data=True)
    om.ir_version = 10  # py3.8 onnxruntime 1.19 reads IR <= 10
    onnx.save(om, a.onnx_out, save_as_external_data=False)
    import onnxruntime as ort
    sess = ort.InferenceSession(a.onnx_out, providers=["CPUExecutionProvider"])
    one = xva[:1].astype(np.float32); sess.run(None, {"ela": one})
    t0 = time.time()
    for _ in range(10):
        sess.run(None, {"ela": one})
    model_ms = (time.time() - t0) * 100.0
    sample = xva[:16].astype(np.float32)
    with torch.no_grad():
        ref = model(torch.from_numpy(sample)).numpy().ravel()
    got = sess.run(None, {"ela": sample})[0].ravel()
    parity = float(np.max(np.abs(ref - got)))
    print("PyTorch vs ONNX Runtime max |logit diff|: %.2e" % parity)
    if parity > 1e-3:
        raise SystemExit("ONNX parity check failed")

    sidecar = {"doc_type": a.doc_type, "threshold": thr, "val_at_threshold": final, "val_at_0.5": default,
               "parity_max_abs_diff": parity, "history": history, "opset": 12, "ir_version": 10,
               "features": a.features, "input_size": a.size, "model_ms_per_image": model_ms,
               "regularisation": {"weight_decay": a.weight_decay, "label_smoothing": a.label_smoothing,
                                  "dropout": a.dropout},
               "data": {"train": int(len(ytr)), "val": int(len(yva))}}
    with open(os.path.splitext(a.onnx_out)[0] + ".json", "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, indent=1)
    print("exported", a.onnx_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
