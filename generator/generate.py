"""Entry point for the synthetic data generator.

Usage (PowerShell, from the repo root, with .venv active):
    python generator/generate.py --scale dev --seed 42

For now it writes the dimension tables only; the auction flow comes in S1.3.
"""

import argparse
from pathlib import Path

import config
from dimensions import build_dimensions


def write_csv(df, path):
    # Fixed line endings so files are byte-identical on Windows and Linux.
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, lineterminator="\n")


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic ad auction data.")
    parser.add_argument("--scale", choices=config.SCALES, default="dev")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data"))
    args = parser.parse_args()

    n_days = config.SCALES[args.scale]["n_days"]
    out_dir = args.out / args.scale

    dims = build_dimensions(args.seed, n_days)
    for name, df in dims.items():
        write_csv(df, out_dir / "dimensions" / f"{name}.csv")
        print(f"{name:<12} {len(df):>5} rows")
    print(f"Written to {out_dir / 'dimensions'}")


if __name__ == "__main__":
    main()
