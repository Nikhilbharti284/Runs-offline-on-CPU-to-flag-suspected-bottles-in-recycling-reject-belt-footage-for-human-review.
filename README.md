# Belt Audit

Belt Audit helps a supervisor inspect a recorded recycling reject stream. It finds time windows containing bottle-like objects, draws boxes on the evidence, and lets a reviewer decide whether the line could recover anything in each clip. It runs offline on a CPU. A bundled MobileNet-SSD baseline makes the first scan possible without training or downloading weights.

**Release status:** evaluated engineering pilot. A facility must validate the detector against its own waste stream before relying on the results. The model recognises the general VOC bottle class. Material, contamination, and local recovery rules require human judgement. Several bottles can share a clip, and one bottle can appear in consecutive clips.

## Run locally

Tested on Linux x86-64, Python 3.12, with FFmpeg including the libx264 encoder. Install FFmpeg through your OS package manager. Disk space for footage and clips is separate from the RAM budget.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p runs
python audit.py scan reject-line.mp4 runs/shift01
python audit.py review runs/shift01
```

Open http://127.0.0.1:8770 in a browser. Review each clip and choose Confirmed, Dismissed, or Uncertain. Decisions persist in SQLite when the server restarts. Use Ctrl+C to stop. For a small edge machine, run the scan there, then copy the completed run directory to a workstation for review.

```sh
python audit.py export runs/shift01 > events.csv
python audit.py periods runs/shift01 > periods.csv
python -m unittest discover -s tests -v
```

The periods report ranks 15-minute intervals containing alerts by confirmed windows and shows pending counts. Complete review before comparing intervals, and account for a short final interval. The events CSV preserves timestamps and clip names. Completed outputs include run.json with the source hash and model hashes. Scans require a fresh run name. A failed decode never publishes a completed run. An ungraceful shutdown may leave a temporary directory in the output parent.

## Input and execution profile

Use a local MOV or MP4 containing one fixed camera view of the reject belt, up to 1920 × 1080 pixels. Analysis uses the first video stream, resets time to zero, samples four frames per second, and fits the image in 480 × 270 pixels. Out-of-belt objects can trigger alerts. Supply a cropped belt recording if needed. Objects visible for less than 250 ms can fall between samples.

Single-thread CPU inference checks the full image and four overlapping tiles. A 0.45 default threshold selects the VOC bottle class. Overlapping detections are merged by non-maximum suppression. Each positive four-second window produces one low-resolution, silent, annotated H.264 clip. Save the source recording separately for full-resolution investigation. Adjust the threshold with `--threshold 0.55` using a separate calibration shift.

## 500 MB deployment budget

See [validation results](VALIDATION.md) for measured process-tree memory and detector errors. The worker streams frames and buffers up to four seconds of scaled video. The 500 MB target applies to the scanner, including its decoder and encoder. Browser and OS memory need a separate allowance. For a hard 500,000,000-byte worker limit on a Linux Docker host with swap accounting:

```sh
docker build -t belt-audit .
mkdir -p runs
docker run --rm --network none --memory 500000000 --memory-swap 500000000 \
  --user "$(id -u):$(id -g)" -v "$PWD/reject-line.mp4:/input.mp4:ro" \
  -v "$PWD/runs:/runs" belt-audit scan /input.mp4 /runs/shift01
```

The container recipe is supplied for deployment. The measured runs used native processes. Measure on each target device and codec, including thermal throttling and worst-case alert density. A hard limit can terminate a job if it exceeds its allowance.

## Plant acceptance

1. Have the operator define a recoverable bottle and specify the allowable miss rate, false windows per hour and review time per shift.
2. Calibrate on one set of complete shifts. Reserve independent shifts with different lighting, belt loads, bottle colours and crushed material.
3. Independently annotate **all** recoverable bottles in the full held-out footage. Record one reference timestamp per bottle (for example, crossing a fixed line), relative to the video start. Use ascending seconds in a CSV headed `seconds`.
4. Run `python tools/evaluate.py runs/shift01 truth.csv`. Window coverage measures the fraction of reference timestamps inside flagged windows. An incidental detection in the same window also counts. False windows/hour counts flagged windows containing zero reference timestamps. Review fraction is the flagged duration divided by the sampled duration. For object-level claims, independently match individual boxes and tracks.
5. Compare results per shift against the operator's agreed thresholds. Retain dismissed, uncertain and missed cases for site-specific model development. A camera or belt change calls for repeat validation.

## Model provenance

Bundled graph and weights from [chuanqi305/MobileNet-SSD](https://github.com/chuanqi305/MobileNet-SSD/tree/bb17b6c3eef36d80be441ae8e5339be66e8e3b7a). The upstream MIT notice is in [models/LICENSE](models/LICENSE). File integrity is checked before each scan. The project includes no plant footage.
