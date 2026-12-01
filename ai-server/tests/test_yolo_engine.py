import hashlib
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import numpy as np
import pytest

from models.yolo_engine import sha256_file, xyxy_to_xywh
from scripts.bench import summarize

ROOT = Path(__file__).resolve().parents[1]


def test_xyxy_to_xywh_converts_corners():
    assert xyxy_to_xywh([10, 20, 110, 70], width=640, height=480) == (10.0, 20.0, 100.0, 50.0)


def test_xyxy_to_xywh_clips_to_image():
    assert xyxy_to_xywh([-5, -5, 700, 500], width=640, height=480) == (0.0, 0.0, 640.0, 480.0)


def test_xyxy_to_xywh_rounds_to_one_decimal():
    assert xyxy_to_xywh([1.234, 2.345, 3.456, 4.567], width=10, height=10) == (1.2, 2.3, 2.2, 2.2)


def test_importing_engine_module_does_not_load_ultralytics():
    code = "import sys, models.yolo_engine; sys.exit('ultralytics' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT)
    assert result.returncode == 0


def test_sha256_file(tmp_path):
    path = tmp_path / "w.bin"
    path.write_bytes(b"abc")
    assert sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_bench_summary():
    stats = summarize([float(v) for v in range(1, 101)])
    assert stats["p50"] == pytest.approx(50.5)
    assert stats["p95"] == pytest.approx(95.05)
    assert stats["max"] == 100.0


class _FakeTensor:
    def __init__(self, values):
        self._values = values

    def tolist(self):
        return self._values


class _FakeBoxes:
    def __init__(self, xyxy, conf, cls):
        self.xyxy, self.conf, self.cls = _FakeTensor(xyxy), _FakeTensor(conf), _FakeTensor(cls)


class _FakeYOLO:
    """Stands in for ultralytics.YOLO; records how many predict calls overlap."""

    names = {0: "foreign_object", 1: "crack"}
    active = 0
    max_active = 0

    def __init__(self, weights):
        self.weights = weights

    def predict(self, image, imgsz, conf, verbose):
        cls = type(self)
        cls.active += 1
        cls.max_active = max(cls.max_active, cls.active)
        time.sleep(0.02)
        cls.active -= 1
        boxes = _FakeBoxes([[-4.0, 10.0, 50.0, 60.0]], [0.87654], [1.0])
        return [types.SimpleNamespace(boxes=boxes)]


@pytest.fixture
def fake_yolo_engine(monkeypatch, tmp_path):
    """YoloEngine wired to a fake ultralytics module, so the test needs no torch."""
    monkeypatch.setitem(sys.modules, "ultralytics", types.SimpleNamespace(YOLO=_FakeYOLO))
    _FakeYOLO.active = _FakeYOLO.max_active = 0
    weights = tmp_path / "w.pt"
    weights.write_bytes(b"abc")
    from models.yolo_engine import YoloEngine

    return YoloEngine(weights=weights, imgsz=640, min_conf=0.10)


def test_yolo_engine_maps_boxes_to_candidates(fake_yolo_engine):
    image = np.zeros((48, 64, 3), dtype=np.uint8)
    (cand,) = fake_yolo_engine.detect(image)
    assert cand.defect_type == "crack"
    assert cand.confidence == 0.877
    assert cand.bbox == (0.0, 10.0, 50.0, 38.0)  # clipped to 64x48
    assert fake_yolo_engine.class_names == ["foreign_object", "crack"]
    assert fake_yolo_engine.weights_sha256 == sha256_file_of(b"abc")


def test_yolo_engine_serialises_concurrent_calls(fake_yolo_engine):
    image = np.zeros((8, 8, 3), dtype=np.uint8)
    threads = [threading.Thread(target=fake_yolo_engine.detect, args=(image,)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert _FakeYOLO.max_active == 1


def sha256_file_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
