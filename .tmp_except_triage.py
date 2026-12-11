import io
import os
import re
from collections import Counter

roots = ["runtime", "apps", "packages", "scripts", "tests"]
hits = []
for root in roots:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"__pycache__", ".venv", "node_modules"}]
        for name in filenames:
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            try:
                text = io.open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            if "except Exception" not in text:
                continue
            lines = text.split("\n")
            for index, line in enumerate(lines):
                if "except Exception" not in line:
                    continue
                indent = len(line) - len(line.lstrip())
                tail = []
                for follow in lines[index + 1:index + 5]:
                    if not follow.strip():
                        continue
                    if len(follow) - len(follow.lstrip()) <= indent:
                        break
                    tail.append(follow.strip())
                hits.append((path, index + 1, line.strip(), tail[:2]))

print("total except Exception:", len(hits))
by_file = Counter(path for path, _, _, _ in hits)
for path, count in by_file.most_common(15):
    print("%4d  %s" % (count, path))

kinds = Counter()
for path, _, _, tail in hits:
    joined = " ".join(tail)
    if "raise" in joined:
        kinds["re-raise"] += 1
    elif re.search(r"return\s+\(\s*(HTTPStatus|status)", joined) or "status_code" in joined:
        kinds["http-response"] += 1
    elif "return None" in joined or "return {}" in joined:
        kinds["return-empty"] += 1
    elif "log" in joined.lower() or "print" in joined or "warning" in joined:
        kinds["log-only"] += 1
    elif joined.strip() == "pass":
        kinds["pass"] += 1
    else:
        kinds["other"] += 1
print("\nhandler shapes:", dict(kinds))
