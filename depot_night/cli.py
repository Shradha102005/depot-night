"""Command-line entry point for Depot Night."""

import argparse
from pathlib import Path
from typing import Optional, Sequence

from depot_night.io_csv import read_tasks_csv, write_part1_checks_csv
from depot_night.validation import validate_tasks


def run_part1(data_dir: Path, out_dir: Path) -> Path:
    """Execute Part 1: read tasks.csv from data_dir and write part1_checks.csv to out_dir."""
    tasks_path = data_dir / "tasks.csv"
    output_path = out_dir / "part1_checks.csv"

    rows = read_tasks_csv(tasks_path)
    results = validate_tasks(rows)
    write_part1_checks_csv(output_path, results)
    return output_path


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Depot Night task validation and planning pipeline."
    )
    parser.add_argument(
        "--data",
        default="./data",
        help="Input directory containing tasks.csv (default: ./data).",
    )
    parser.add_argument(
        "--out",
        default="./out",
        help="Output directory for generated CSV files (default: ./out).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI main function."""
    parser = build_parser()
    args = parser.parse_args(argv)
    run_part1(Path(args.data), Path(args.out))
    return 0
