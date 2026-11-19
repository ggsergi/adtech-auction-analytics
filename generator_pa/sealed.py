"""Sealed experiment parameters and ground truth.

The real treatment parameters live in data/pa/sealed/experiment_params.json, which is
git-ignored (data/) and never loaded into BigQuery. The repo only holds:
- experiment_params.template.json: the parameter names, with placeholder values;
- sealed_params.sha256: the hash of the real file, so it can be verified after unsealing.

Do not print or log the values. Analysts open the sealed folder only after writing
their pre-analysis memo (docs/product_analytics_design.md, "Ground truth").
"""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
HASH_FILE = HERE / "sealed_params.sha256"
REQUIRED = {
    "exp001": ["cta_contact_mult", "cta_submit_mult"],
    "exp002": ["card_click_mult"],
    "exp003": ["badge_contact_mult"],
    "interaction": ["contact_mult"],
}


def sealed_dir(out_root):
    return Path(out_root) / "sealed"


def load_params(out_root):
    path = sealed_dir(out_root) / "experiment_params.json"
    if not path.exists():
        raise SystemExit(f"Sealed parameter file not found: {path}. It is created once, outside the repo "
                         "(see docs/product_analytics_design.md). The generator cannot run without it.")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if HASH_FILE.exists() and HASH_FILE.read_text().strip() != digest:
        raise SystemExit("Sealed parameter file does not match generator_pa/sealed_params.sha256.")
    params = json.loads(raw)
    for group, keys in REQUIRED.items():
        for k in keys:
            if k not in params.get(group, {}):
                raise SystemExit(f"Sealed parameter missing: {group}.{k}")
    return params, digest


def write_ground_truth(out_dir, payload):
    """Writes data/pa/<scale>/sealed/ground_truth.json (never printed, never loaded)."""
    path = Path(out_dir) / "sealed" / "ground_truth.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    return path
