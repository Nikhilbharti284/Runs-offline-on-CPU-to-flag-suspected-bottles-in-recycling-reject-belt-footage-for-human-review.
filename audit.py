"""Offline reject-stream review for recorded video."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from urllib.parse import parse_qs
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT, RATE, WINDOW = 480, 270, 4, 4
HASHES = {
    "deploy.prototxt": "2d180f723b3109e21f8287f6b3c691390d07b60eed998327cd3259ffa0e50608",
    "mobilenet.caffemodel": "52eed8be80522c152a17fb56740de705b79881bde1a167e0e747310523685fc7",
}
# Keep numerical libraries from allocating worker stacks for every host core.
for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[name] = "1"


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


class BottleDetector:
    def __init__(self, threshold):
        import cv2
        cv2.setNumThreads(1)
        cv2.ocl.setUseOpenCL(False)
        model = ROOT / "models"
        for name, expected in HASHES.items():
            if digest(model / name) != expected:
                raise ValueError(f"Model checksum mismatch: {name}")
        self.net = cv2.dnn.readNetFromCaffe(str(model / "deploy.prototxt"),
                                            str(model / "mobilenet.caffemodel"))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.threshold = threshold

    def annotate(self, frame):
        import cv2
        boxes = []
        tile_w, tile_h = WIDTH * 3 // 5, HEIGHT * 3 // 5
        regions = [(0, 0, WIDTH, HEIGHT)]
        regions.extend((x, y, tile_w, tile_h) for x in (0, WIDTH - tile_w)
                       for y in (0, HEIGHT - tile_h))
        for left, top, width, height in regions:
            region = frame[top:top + height, left:left + width]
            blob = cv2.dnn.blobFromImage(region, 1 / 127.5, (300, 300), (127.5,) * 3)
            self.net.setInput(blob)
            for _, label, confidence, x1, y1, x2, y2 in self.net.forward().reshape(-1, 7):
                if int(label) == 5 and confidence >= self.threshold:
                    boxes.append((left + int(x1 * width), top + int(y1 * height),
                                  int((x2 - x1) * width), int((y2 - y1) * height),
                                  float(confidence)))
        score = max((box[4] for box in boxes), default=0.)
        if boxes:
            keep = cv2.dnn.NMSBoxes([box[:4] for box in boxes], [box[4] for box in boxes],
                                    0.0, 0.4)
            for index in keep.flatten():
                x, y, w, h, _ = boxes[index]
                cv2.rectangle(frame, (x, y), (x + w, y + h), (60, 255, 60), 2)
        return score


def decode(path):
    scale = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease"
    filters = f"setpts=PTS-STARTPTS,fps={RATE},{scale},pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
           "-f", "mov", "-threads", "1", "-max_pixels", str(1920 * 1080), "-i", str(path),
           "-map", "0:v:0", "-filter_threads", "1", "-vf", filters, "-threads", "1",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
    size = WIDTH * HEIGHT * 3
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        try:
            while data := process.stdout.read(size):
                if len(data) != size:
                    raise ValueError("Incomplete decoded frame")
                yield data
            if process.wait():
                raise ValueError("Video decode failed")
        finally:
            if process.poll() is None:
                process.kill()


def save_window(directory, database, start, frames, score):
    if score == 0:
        return
    name = f"clip-{start:09d}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "bgr24",
           "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(RATE), "-i", "pipe:0",
           "-filter_threads", "1", "-c:v", "libx264", "-threads", "1", "-preset", "veryfast",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(directory / name)]
    subprocess.run(cmd, input=b"".join(frames), check=True)
    database.execute("insert into events(start,end,score,clip) values (?,?,?,?)",
                     (start / RATE, (start + len(frames)) / RATE, score, name))


def scan(video, output, threshold):
    import numpy as np
    video = video.resolve(strict=True)
    if not video.is_file() or not 0.25 <= threshold <= 1:
        raise ValueError("Provide a local MP4/MOV and a threshold from 0.25 to 1")
    if output.exists():
        raise ValueError("Choose a fresh output directory")
    detector = BottleDetector(threshold)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        run = Path(temp) / "result"
        run.mkdir()
        db = sqlite3.connect(run / "audit.sqlite")
        try:
            db.execute("""create table events(id integer primary key, start real, end real,
                       score real, clip text, decision text default 'pending')""")
            frames, peak, count = [], 0.0, 0
            for raw in decode(video):
                frame = np.frombuffer(raw, np.uint8).reshape(HEIGHT, WIDTH, 3).copy()
                peak = max(peak, detector.annotate(frame))
                frames.append(frame.tobytes())
                count += 1
                if len(frames) == RATE * WINDOW:
                    save_window(run, db, count - len(frames), frames, peak)
                    frames, peak = [], 0.0
            if count == 0:
                raise ValueError("No video samples decoded")
            save_window(run, db, count - len(frames), frames, peak)
            db.commit()
        finally:
            db.close()
        manifest = dict(source=video.name, sha256=digest(video), sampled_seconds=count / RATE,
                        sample_fps=RATE, window_seconds=WINDOW, threshold=threshold,
                        model_sha256=HASHES, version="0.1.0")
        (run / "run.json").write_text(json.dumps(manifest, indent=2))
        run.rename(output)


def review(run, port):
    db = sqlite3.connect(f"{(run / 'audit.sqlite').resolve().as_uri()}?mode=rw", uri=True)
    from secrets import token_hex
    token = token_hex(24)

    class Handler(BaseHTTPRequestHandler):
        def parse_request(self):
            if not super().parse_request():
                return False
            if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
                self.send_error(403)
                return False
            return True

        def reply(self, body, mime="text/html; charset=utf-8"):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                row = db.execute("select id,start,end,score,clip from events where decision='pending' order by start limit 1").fetchone()
                if not row:
                    self.reply(b"<title>Belt Audit</title><h1>Review complete</h1>")
                    return
                event, start, end, score, clip = row
                page = f"""<!doctype html><meta name="viewport" content="width=device-width">
                <title>Belt Audit</title><main style="max-width:44rem;margin:3rem auto;font:18px system-ui">
                <h1>Reject belt review</h1><p>{start:.2f} to {end:.2f} seconds &middot; Peak bottle score {score:.2f}</p>
                <video controls autoplay muted loop width="100%" src="/clip/{event}"></video>
                <p>Does this clip show at least one bottle the line could recover?</p>
                <form method="post" action="/decision"><input type="hidden" name="id" value="{event}">
                <input type="hidden" name="token" value="{token}">"""
                for decision in ("confirmed", "dismissed", "uncertain"):
                    page += f'<button name="decision" value="{decision}">{decision.title()}</button> '
                self.reply((page + "</form></main>").encode())
            elif self.path.startswith("/clip/") and self.path[6:].isdecimal():
                row = db.execute("select clip from events where id=?", (self.path[6:],)).fetchone()
                if row:
                    self.reply((run / row[0]).read_bytes(), "video/mp4")
                else:
                    self.send_error(404)
            else:
                self.send_error(404)

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            if self.path != "/decision" or not length.isdecimal() or int(length) > 1024:
                self.send_error(400)
                return
            fields = parse_qs(self.rfile.read(int(length)).decode("ascii", "replace"))
            decision = fields.get("decision", [""])[0]
            if fields.get("token") != [token] or decision not in ("confirmed", "dismissed", "uncertain"):
                self.send_error(403)
                return
            with db:
                db.execute("update events set decision=? where id=? and decision='pending'",
                           (decision, fields.get("id", [""])[0]))
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    try:
        with HTTPServer(("127.0.0.1", port), Handler) as server:
            print(f"Open http://127.0.0.1:{port}", flush=True)
            server.serve_forever()
    finally:
        db.close()


def export(run):
    import sys
    writer = csv.writer(sys.stdout)
    with sqlite3.connect(f"{(run / 'audit.sqlite').resolve().as_uri()}?mode=ro", uri=True) as db:
        rows = db.execute("select id,start,end,score,clip,decision from events order by start")
        writer.writerow([field[0] for field in rows.description])
        writer.writerows(rows)


def periods(run):
    """Rank 15-minute intervals by confirmed four-second windows."""
    import sys
    writer = csv.writer(sys.stdout)
    writer.writerow(["start_seconds", "end_seconds", "flagged_windows",
                     "confirmed_windows", "pending_windows", "uncertain_windows"])
    duration = json.loads((run / "run.json").read_text())["sampled_seconds"]
    with sqlite3.connect(f"{(run / 'audit.sqlite').resolve().as_uri()}?mode=ro", uri=True) as db:
        rows = db.execute("""select cast(start/900 as integer)*900 as bucket,
                          count(*),sum(decision='confirmed'),sum(decision='pending'),
                          sum(decision='uncertain') from events group by bucket
                          order by 3 desc,2 desc,bucket""")
        for start, *counts in rows:
            writer.writerow([start, min(start + 900, duration), *counts])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("scan")
    p.add_argument("video", type=Path)
    p.add_argument("run", type=Path)
    p.add_argument("--threshold", type=float, default=0.45)
    p = commands.add_parser("review")
    p.add_argument("run", type=Path)
    p.add_argument("--port", type=int, default=8770)
    commands.add_parser("export").add_argument("run", type=Path)
    commands.add_parser("periods").add_argument("run", type=Path)
    args = parser.parse_args()
    if args.command == "scan":
        scan(args.video, args.run, args.threshold)
    elif args.command == "review":
        review(args.run, args.port)
    elif args.command == "periods":
        periods(args.run)
    else:
        export(args.run)
