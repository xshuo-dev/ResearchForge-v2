import json
import os
import subprocess
import sys
import time

child1 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"])
child2 = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1800)"])
payload = {
    "parent": os.getpid(),
    "children": [child1.pid, child2.pid],
    "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
}
with open("pids.json", "w", encoding="utf-8") as handle:
    json.dump(payload, handle, indent=2)
time.sleep(1800)
