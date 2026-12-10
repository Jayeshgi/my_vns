import json
from pathlib import Path

# Shared by the authenticated selector endpoint and registration validation.
CATALOG = json.loads(
    Path(__file__).with_name("vehicle_catalog.json").read_text(encoding="utf8")
)
