"""Report image-level bottle presence on an extracted COCO128 test fixture."""
import os
os.environ["OPENBLAS_NUM_THREADS"] = "1"
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit import BottleDetector, WIDTH, HEIGHT
import cv2
import numpy as np

root = Path(sys.argv[1])
detector = BottleDetector(.45)
counts = dict(tp=0, fp=0, tn=0, fn=0)
images = sorted((root / "images/train2017").glob("*.jpg"))
if len(images) != 128:
    raise ValueError("Expected the 128-image COCO128 fixture")
for image in images:
    labels = root / "labels/train2017" / (image.stem + ".txt")
    positive = labels.exists() and any(line.startswith("39 ") for line in labels.read_text().splitlines())
    photo = cv2.imread(str(image))
    h, w = photo.shape[:2]
    scale = min(WIDTH/w, HEIGHT/h)
    rw, rh = round(w*scale), round(h*scale)
    x, y = (WIDTH-rw)//2, (HEIGHT-rh)//2
    frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    frame[y:y+rh, x:x+rw] = cv2.resize(photo, (rw, rh))
    detected = detector.annotate(frame) > 0
    if positive:
        counts["tp" if detected else "fn"] += 1
    else:
        counts["fp" if detected else "tn"] += 1
print(json.dumps(counts))
