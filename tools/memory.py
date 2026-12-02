"""Sample a Linux command and all its living descendants. Requires psutil."""
import json
import subprocess
import sys
import time
import psutil

start = time.monotonic()
peak = 0
with subprocess.Popen(sys.argv[1:]) as child:
    root = psutil.Process(child.pid)
    while child.poll() is None:
        total = 0
        try:
            family = [root, *root.children(recursive=True)]
        except psutil.NoSuchProcess:
            continue
        for process in family:
            try:
                total += process.memory_info().rss
            except psutil.NoSuchProcess:
                pass
        peak = max(peak, total)
        time.sleep(.01)
print(json.dumps(dict(sampled_peak_rss_bytes=peak, elapsed_seconds=round(time.monotonic()-start, 3),
                      interval_ms=10, exit_code=child.returncode)))
sys.exit(child.returncode or int(peak >= 500_000_000))
