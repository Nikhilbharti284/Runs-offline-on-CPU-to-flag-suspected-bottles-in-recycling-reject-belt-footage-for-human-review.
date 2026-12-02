# Validation record

## CPU worker

Two H.264/MP4 fixtures at 1920 × 1080 and 25 fps were created from COCO train2017 image 000000000142. One repeated the same image for 16 seconds. The other concatenated four copies for 64 seconds. Every four-second window triggered, exercising inference and evidence encoding throughout. These tests exercise memory and workflow on static content. Real, high-motion, long-duration footage still requires measurement.

| Video duration | Clips written | Elapsed time | Sampled peak, summed process-tree RSS |
|---:|---:|---:|---:|
| 16 s | 4 | 14.10 s | 270,761,984 bytes |
| 64 s | 16 | 53.95 s | 271,425,536 bytes |

The monitor sampled at 10 ms and included the Python worker and concurrent FFmpeg processes. RSS can double-count shared pages and sampling can miss a brief peak. OS, browser, filesystem cache and the monitor itself are outside this measurement. No cgroup controller was mounted on the test host, so enforcement of the Docker limit was not verified here.

To reproduce using an extracted COCO128 directory, from the project root:

```sh
ffmpeg -loop 1 -i coco128/images/train2017/000000000142.jpg -t 16 \
  -vf 'scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2' \
  -filter_threads 1 -threads 1 -c:v libx264 -pix_fmt yuv420p sample16.mp4
ffmpeg -stream_loop 3 -i sample16.mp4 -c copy sample64.mp4
python -m pip install psutil
python tools/memory.py python audit.py scan sample64.mp4 runs/memory-test
```

## Detection baseline

On all 128 COCO128 photographs, treating each image as a bottle-present or bottle-absent decision at the default threshold, the tiled detector yielded 3 true positives, 3 misses, 10 false positives and 112 true negatives. That is 50% image-level recall and 23% precision on this small set. COCO class 39 supplied the bottle-presence labels. COCO128 includes general scenes and only six bottle-positive images. The results establish neither plastic identification nor reject-line performance. Do not quote these figures as industrial accuracy.

Download [COCO128](https://ultralytics.com/assets/coco128.zip), extract it, then run:

```sh
python tools/photo_check.py /path/to/coco128
```

## Workflow verification

Automated regression tests cover real-model inference on blank video, rejection of invalid input, refusal to reuse a completed run, a forced positive final partial window, clip decoding, CSV export, truth boundary checks and window evaluation. An additional local HTTP check fetched a positive clip, submitted a reviewer decision and verified queue advancement and the persisted CSV decision. Whole-shift field accuracy, cold start on a 500 MB physical machine and container execution remain unverified.

## Recipient first-run check

A fresh GitHub checkout installed the pinned dependencies in an isolated Python 3.12.16 environment. Linux FFmpeg 7.1.5 decoded the included eight-second illustrated demo and encoded its single alert clip at 0–4 seconds. The demo truth CSV gave one covered timestamp, zero false windows and a 0.5 review fraction. A separate 16-second 1080p H.264 fixture produced four clips in 15.41 seconds with 270,635,008 bytes of sampled peak worker-tree RSS. These fixture results check the software path. The held-out plant evaluation in the README is still required.

The GitHub Actions CPU pipeline also builds the Docker image and runs the included demo with networking disabled, a 500,000,000-byte memory limit and the same memory-plus-swap limit. Consult the workflow status for the specific commit being deployed.
