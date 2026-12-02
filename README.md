# Belt Audit

Belt Audit helps a supervisor inspect a recorded recycling reject stream. It finds time windows containing bottle-like objects, draws boxes on the evidence, and lets a reviewer decide whether the line could recover anything in each clip. It runs offline on a CPU. A bundled MobileNet-SSD baseline makes the first scan possible without training or downloading weights.

**Release status:** evaluated engineering pilot. A facility must validate the detector against its own waste stream before relying on the results. The model recognises the general VOC bottle class. Material, contamination, and local recovery rules require human judgement. Several bottles can share a clip, and one bottle can appear in consecutive clips.

## First run with the included demo

Start in the project directory containing `audit.py`. Download and extract the GitHub source ZIP, or clone the repository. On Ubuntu 24.04, install the prerequisites:

```sh
sudo apt-get update
sudo apt-get install -y python3.12-venv ffmpeg
```

The reference environment is Linux x86-64 with Python 3.12 and an FFmpeg build that includes libx264. Initial dependency installation requires internet or a local package mirror. Scanning and reviewing work offline.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p runs
python audit.py scan examples/demo.mp4 runs/demo
python audit.py review runs/demo
```

Open **http://127.0.0.1:8770** on the same machine. The eight-second demo shows an illustrated bottle for four seconds followed by a blank scene. Expect one annotated clip covering **0.00 to 4.00 seconds**. Play it, select **Confirmed**, and check that the page says **Review complete**. Stop the server with Ctrl+C before running the next commands in the same terminal.

```sh
python audit.py export runs/demo > events.csv
python audit.py periods runs/demo > periods.csv
python tools/evaluate.py runs/demo examples/demo-truth.csv
```

The event CSV should contain one reviewed row with decision `confirmed`. The periods CSV should show one confirmed window. The evaluation should report one flagged window and a review fraction of 0.5. This illustrated example checks installation and workflow. See [validation results](VALIDATION.md) for detection limitations on photographs.

## Scan a plant recording

Replace the quoted path with an actual local recording. Use a fresh output directory for every new scan. To continue an existing review, run only the review command for that directory.

```sh
python audit.py scan "/path/to/reject-line.mp4" runs/shift01
python audit.py review runs/shift01
```

Open the local review page. Choose **Confirmed** when a clip contains an item your facility can recover, **Dismissed** for a false alert, or **Uncertain** when the footage is inconclusive. Decisions persist in SQLite. A run with zero flagged clips also displays **Review complete** and produces a header-only event CSV. For a small edge machine, copy the completed run directory to a workstation and run the review command there. The scanner keeps analysis outputs local.

```sh
python audit.py export runs/shift01 > shift01-events.csv
python audit.py periods runs/shift01 > shift01-periods.csv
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

## Common first-run issues

| Symptom | What to do |
|---|---|
| FFmpeg missing or unknown libx264 encoder | Install FFmpeg with libx264. Check with `ffmpeg -hide_banner -encoders` and look for `libx264`. |
| Run directory already exists | Resume it with `review`, or use a new name for a fresh scan. |
| Address already in use | Run `python audit.py review runs/demo --port 8771` and open http://127.0.0.1:8771. |
| Model checksum mismatch | Extract a fresh copy of the project with its complete `models/` directory. |
| Blank or missed plant detections | Check framing, sampling rate, lighting and scale against the input profile, then measure misses on independently labelled shifts. |

## Model provenance

Bundled graph and weights from [chuanqi305/MobileNet-SSD](https://github.com/chuanqi305/MobileNet-SSD/tree/bb17b6c3eef36d80be441ae8e5339be66e8e3b7a). The upstream MIT notice is in [models/LICENSE](models/LICENSE). File integrity is checked before each scan. The project includes no plant footage.
