#!/usr/bin/env python3
# python3 convert_meditations_images.py --input-dir Meditations --output-dir Meditations_jpeg_200 --overwrite
# python3 convert_meditations_images.py --input-dir White_Noise --output-dir White_Noise_jpeg_400 --overwrite
# python3 convert_meditations_images.py --input-dir Music --output-dir Music_jpeg_400 --overwrite

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_SIZE_KB = 10000
MAX_SIZE_PIXELS = 800

@dataclass
class ConvertResult:
    input_path: Path
    output_path: Path
    input_size: int
    output_size: int
    input_width: int
    input_height: int
    output_width: int
    output_height: int
    quality: int
    max_edge_used: int
    under_limit: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Convert AVIF images to JPEG and resize for mobile display while trying to keep each file under target size."
        )
    )
    parser.add_argument(
        "--input-dir",
        default="Meditations",
        help="Input directory containing .avif files (default: Meditations)",
    )
    parser.add_argument(
        "--output-dir",
        default="Meditations_jpeg",
        help="Output directory for converted .jpg files (default: Meditations_jpeg)",
    )
    parser.add_argument(
        "--max-edge",
        type=int,
        default=MAX_SIZE_PIXELS,
        help="Resize so longer edge is at most this value in pixels (default: 400)",
    )
    parser.add_argument(
        "--min-edge",
        type=int,
        default=MAX_SIZE_PIXELS,
        help="Minimum longer edge allowed when shrinking to meet size target (default: 400)",
    )
    parser.add_argument(
        "--target-kb",
        type=int,
        default=MAX_SIZE_KB,
        help="Maximum output size per image in KB (default: 1000 ~= 1MB)",
    )
    parser.add_argument(
        "--start-q",
        type=int,
        default=2,
        help="Initial ffmpeg JPEG quality scale (2 best, 31 worst). Default: 2",
    )
    parser.add_argument(
        "--max-q",
        type=int,
        default=2,
        help="Maximum ffmpeg JPEG quality scale allowed (default: 2)",
    )
    parser.add_argument(
        "--q-step",
        type=int,
        default=2,
        help="Step to increase ffmpeg quality scale during retries (default: 2)",
    )
    parser.add_argument(
        "--edge-step-ratio",
        type=float,
        default=0.9,
        help="When size still too big, shrink edge by this ratio (default: 0.9)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing output files",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Process files recursively",
    )
    parser.add_argument(
        "--input-ext",
        default="avif",
        help="Input file extension to search and convert (e.g. avif, png, webp). Default: avif",
    )
    return parser.parse_args()


def ensure_tool_exists(tool_name: str) -> None:
    if shutil.which(tool_name) is None:
        print(f"[ERROR] Missing required tool: {tool_name}")
        sys.exit(1)


def run_command(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True)


def probe_dimensions(path: Path) -> tuple[int, int]:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=p=0",
        str(path),
    ]
    process = run_command(command)
    if process.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {process.stderr.strip()}")
    raw = process.stdout.strip().strip(",")
    width_str, height_str = raw.split(",")[:2]
    return int(width_str), int(height_str)


def build_scale_filter(max_edge: int) -> str:
    return (
        f"scale='if(gte(iw,ih),min(iw,{max_edge}),-2)':'if(gte(ih,iw),min(ih,{max_edge}),-2)'"
    )


def encode_jpeg(input_path: Path, output_path: Path, max_edge: int, quality_q: int) -> None:
    command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vf",
        build_scale_filter(max_edge),
        "-frames:v",
        "1",
        "-q:v",
        str(quality_q),
        "-map_metadata",
        "-1",
        str(output_path),
    ]
    process = run_command(command)
    if process.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {input_path}: {process.stderr.strip()}")


def next_edge(current_edge: int, min_edge: int, ratio: float) -> int:
    if current_edge <= min_edge:
        return min_edge
    updated = int(current_edge * ratio)
    if updated >= current_edge:
        updated = current_edge - 1
    return max(min_edge, updated)


def iter_edges(start_edge: int, min_edge: int, ratio: float) -> list[int]:
    edges: list[int] = []
    current = start_edge
    while current not in edges:
        edges.append(current)
        if current <= min_edge:
            break
        current = next_edge(current, min_edge, ratio)
    return edges


def iter_qualities(start_q: int, max_q: int, step: int) -> list[int]:
    qualities: list[int] = []
    current = start_q
    while current <= max_q:
        qualities.append(current)
        current += step
    if qualities[-1] != max_q:
        qualities.append(max_q)
    return qualities


def convert_one_image(
    input_path: Path,
    output_path: Path,
    target_bytes: int,
    max_edge: int,
    min_edge: int,
    edge_step_ratio: float,
    start_q: int,
    max_q: int,
    q_step: int,
) -> ConvertResult:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    input_width, input_height = probe_dimensions(input_path)
    input_size = input_path.stat().st_size
    source_long_edge = max(input_width, input_height)
    start_edge = min(max_edge, source_long_edge)
    final_min_edge = min(min_edge, start_edge)

    if start_edge <= 0:
        raise RuntimeError(f"Invalid dimensions for {input_path}")

    edges = iter_edges(start_edge, final_min_edge, edge_step_ratio)
    qualities = iter_qualities(start_q, max_q, q_step)

    temp_path = output_path.with_suffix(".tmp.jpg")
    selected: tuple[int, int, int] | None = None
    smallest_attempt: tuple[int, int, int] | None = None

    for edge in edges:
        for quality_q in qualities:
            encode_jpeg(input_path, temp_path, edge, quality_q)
            size_bytes = temp_path.stat().st_size

            if smallest_attempt is None or size_bytes < smallest_attempt[2]:
                smallest_attempt = (edge, quality_q, size_bytes)

            if size_bytes <= target_bytes:
                selected = (edge, quality_q, size_bytes)
                break
        if selected is not None:
            break

    if selected is None:
        if smallest_attempt is None:
            raise RuntimeError(f"No conversion attempts succeeded for {input_path}")
        selected = smallest_attempt
        encode_jpeg(input_path, temp_path, selected[0], selected[1])

    temp_path.replace(output_path)

    output_width, output_height = probe_dimensions(output_path)
    output_size = output_path.stat().st_size

    return ConvertResult(
        input_path=input_path,
        output_path=output_path,
        input_size=input_size,
        output_size=output_size,
        input_width=input_width,
        input_height=input_height,
        output_width=output_width,
        output_height=output_height,
        quality=selected[1],
        max_edge_used=selected[0],
        under_limit=output_size <= target_bytes,
    )


def find_input_files(input_dir: Path, recursive: bool, ext: str) -> list[Path]:
    ext_lower = ext.lower()
    ext_upper = ext.upper()
    patterns = [f"*.{ext_lower}", f"*.{ext_upper}"]
    files: list[Path] = []
    for pattern in patterns:
        if recursive:
            files.extend(input_dir.rglob(pattern))
        else:
            files.extend(input_dir.glob(pattern))
    return sorted(set(files))


def to_output_path(input_path: Path, input_root: Path, output_root: Path) -> Path:
    relative = input_path.relative_to(input_root)
    return output_root / relative.with_suffix(".jpg")


def main() -> None:
    args = parse_args()

    if args.max_edge <= 0 or args.min_edge <= 0:
        print("[ERROR] --max-edge and --min-edge must be > 0")
        sys.exit(1)
    if args.start_q < 2 or args.max_q > 31 or args.start_q > args.max_q:
        print("[ERROR] JPEG quality scale must be in [2..31] and start <= max")
        sys.exit(1)
    if args.q_step <= 0:
        print("[ERROR] --q-step must be > 0")
        sys.exit(1)
    if not (0 < args.edge_step_ratio < 1):
        print("[ERROR] --edge-step-ratio must be between 0 and 1")
        sys.exit(1)

    ensure_tool_exists("ffmpeg")
    ensure_tool_exists("ffprobe")

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    target_bytes = args.target_kb * 1024

    if not input_dir.exists() or not input_dir.is_dir():
        print(f"[ERROR] Input directory not found: {input_dir}")
        sys.exit(1)

    input_files = find_input_files(input_dir, args.recursive, args.input_ext)
    if not input_files:
        print(f"[WARN] No {args.input_ext.upper()} files found in {input_dir}")
        return

    print(
        f"[INFO] Found {len(input_files)} {args.input_ext.upper()} files. Target <= {args.target_kb}KB, max-edge={args.max_edge}px"
    )

    results: list[ConvertResult] = []
    failed: list[tuple[Path, str]] = []

    for input_path in input_files:
        output_path = to_output_path(input_path, input_dir, output_dir)

        if output_path.exists() and not args.overwrite:
            print(f"[SKIP] {output_path} already exists (use --overwrite)")
            continue

        try:
            result = convert_one_image(
                input_path=input_path,
                output_path=output_path,
                target_bytes=target_bytes,
                max_edge=args.max_edge,
                min_edge=args.min_edge,
                edge_step_ratio=args.edge_step_ratio,
                start_q=args.start_q,
                max_q=args.max_q,
                q_step=args.q_step,
            )
            results.append(result)
            state = "OK" if result.under_limit else "OVER"
            print(
                f"[{state}] {result.input_path.name} | "
                f"{result.input_width}x{result.input_height} -> {result.output_width}x{result.output_height} | "
                f"{result.input_size/1024:.1f}KB -> {result.output_size/1024:.1f}KB | q={result.quality}, edge={result.max_edge_used}"
            )
        except Exception as exc:
            failed.append((input_path, str(exc)))
            print(f"[FAIL] {input_path.name}: {exc}")

    if results:
        ok_count = sum(1 for item in results if item.under_limit)
        total_in = sum(item.input_size for item in results)
        total_out = sum(item.output_size for item in results)
        print("\n=== Summary ===")
        print(f"Converted: {len(results)}")
        print(f"Under {args.target_kb}KB: {ok_count}/{len(results)}")
        print(f"Total size: {total_in/1024:.1f}KB -> {total_out/1024:.1f}KB")
        if total_in > 0:
            saved_pct = (1 - (total_out / total_in)) * 100
            print(f"Saved: {saved_pct:.2f}%")

    if failed:
        print("\n=== Failed files ===")
        for file_path, reason in failed:
            print(f"- {file_path}: {reason}")
        sys.exit(1)


if __name__ == "__main__":
    main()
