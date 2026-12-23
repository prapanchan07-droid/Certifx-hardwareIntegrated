import csv
import os
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from generate_tamper_dataset import assign_splits, generate  # noqa: E402


def make_doc(path, seed):
    rng = np.random.RandomState(seed)
    img = np.full((500, 700, 3), 245, np.uint8)
    for k in range(12):
        cv2.putText(img, "Line %d %d" % (k, rng.randint(1000)), (30, 40 + k * 36),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2)
    img[10:90, 560:690] = rng.randint(0, 255, (80, 130, 3))
    cv2.imencode(".jpg", img)[1].tofile(path)


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="tamper_ds_")
        cls.inp = os.path.join(cls.root, "in")
        os.makedirs(cls.inp)
        for i in range(8):
            make_doc(os.path.join(cls.inp, "doc%d.jpg" % i), i + 1)
        make_doc(os.path.join(cls.inp, "doc_twin.jpg"), 1)  # same content as doc0
        cls.before = sorted(os.listdir(cls.inp))
        cls.out = os.path.join(cls.root, "out")
        cls.summary = generate("hsc", cls.inp, cls.out, seed=7, authentic_per_doc=4, tampered_per_doc=4)
        with open(os.path.join(cls.out, "manifest.csv"), newline="") as fh:
            cls.rows = list(csv.DictReader(fh))

    def test_no_document_in_both_splits(self):
        splits = {}
        for r in self.rows:
            splits.setdefault(r["doc_id"], set()).add(r["split"])
        self.assertTrue(all(len(v) == 1 for v in splits.values()))

    def test_twin_files_share_a_split(self):
        s = {r["doc_id"]: r["split"] for r in self.rows}
        self.assertEqual(s["doc0"], s["doc_twin"])

    def test_both_classes_in_both_splits_and_balanced(self):
        for split in ("train", "val"):
            labels = [int(r["label"]) for r in self.rows if r["split"] == split]
            self.assertTrue(0 in labels and 1 in labels)
            self.assertEqual(labels.count(0), labels.count(1))

    def test_compression_is_not_a_class_signal(self):
        for label in ("0", "1"):
            modes = {r["mode"] for r in self.rows if r["label"] == label}
            self.assertEqual(modes, {"single", "double"})
            qs = [int(r["q2"]) for r in self.rows if r["label"] == label]
            self.assertTrue(min(qs) < 70 and max(qs) > 85)

    def test_files_and_masks_written_inputs_untouched(self):
        for r in self.rows:
            self.assertTrue(os.path.isfile(os.path.join(self.out, r["path"])))
            if r["label"] == "1":
                self.assertTrue(os.path.isfile(os.path.join(self.out, r["mask"])))
        self.assertEqual(sorted(os.listdir(self.inp)), self.before)

    def test_split_assignment_is_deterministic(self):
        g = ["a", "b", "c", "d", "e"]
        self.assertEqual(assign_splits(g, 0.2, 1), assign_splits(g, 0.2, 1))
        self.assertEqual(sum(v == "val" for v in assign_splits(g, 0.2, 1).values()), 1)

    def test_refuses_output_inside_input(self):
        with self.assertRaises(SystemExit):
            generate("hsc", self.inp, os.path.join(self.inp, "out"))


if __name__ == "__main__":
    unittest.main()
