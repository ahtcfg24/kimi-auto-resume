#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


counter_path = Path(os.environ["FAKE_KIMI_COUNTER"])
count = int(counter_path.read_text() if counter_path.exists() else "0") + 1
counter_path.write_text(str(count))
Path(os.environ["FAKE_KIMI_CALLS"]).open("a").write(json.dumps(sys.argv[1:]) + "\n")

if count == 1:
    print("Kimi usage limit reached. Please retry after 1s.")
    print("To resume this session: kimi -r ses_integration")
    raise SystemExit(1)

print("Task completed after resume.")
print("To resume this session: kimi -r ses_integration")
