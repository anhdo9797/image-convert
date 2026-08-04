#!/usr/bin/env python3
"""Script to batch resize images and rename them by cleaning Unsplash suffixes.

This script processes a directory of images, reduces their size so that the
longest edge is at most a specified limit (default: 800px), and renames them to
conform to clean naming conventions by removing 'unsplash' markers and
replacing hyphens with underscores.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Optional

# Ensure Pillow is installed, if not, try to import or exit gracefully
try:
    from PIL import Image
except ImportError:
    print("[ERROR] Thư viện 'Pillow' chưa được cài đặt.")
    print("Vui lòng kích hoạt môi trường ảo và cài đặt: pip install Pillow")
    sys.exit(1)


def parse_args() -> argparse.Namespace:
    """Parses command line arguments.

    Returns:
        argparse.Namespace: The parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="Resize images and rename them by cleaning Unsplash markers."
    )
    parser.add_argument(
        "--input-dir",
        "-i",
        default="Soundscape_AI",
        help="Thư mục chứa ảnh gốc (mặc định: Soundscape_AI)",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        default="Soundscape_AI_resized",
        help="Thư mục lưu ảnh sau khi xử lý (mặc định: Soundscape_AI_resized)",
    )
    parser.add_argument(
        "--max-size",
        "-s",
        type=int,
        default=800,
        help="Kích thước tối đa cho cạnh dài nhất của ảnh tính bằng pixel (mặc định: 800)",
    )
    parser.add_argument(
        "--quality",
        "-q",
        type=int,
        default=100,
        help="Chất lượng nén ảnh JPEG/WEBP từ 1-100 (mặc định: 100)",
    )
    parser.add_argument(
        "--overwrite",
        "-w",
        action="store_true",
        help="Ghi đè nếu file đầu ra đã tồn tại",
    )
    parser.add_argument(
        "--output-format",
        "-f",
        default="",
        help="Định dạng ảnh đầu ra mong muốn (ví dụ: jpg, png, webp). Nếu trống sẽ giữ nguyên định dạng gốc.",
    )
    parser.add_argument(
        "--max-kb",
        type=int,
        default=0,
        help="Dung lượng file tối đa mong muốn tính bằng KB. Nếu file đầu ra lớn hơn mức này, sẽ tự động giảm quality và thử lại. (Mặc định: 0 - giới hạn theo file gốc)",
    )
    return parser.parse_args()


def clean_filename(filename: str, output_format: str = "") -> str:
    """Cleans an Unsplash filename and formats index markers.

    Removes trailing 'unsplash' (with optional leading hyphen/underscore),
    converts parentheses markers like '(1)' or ' (1)' into '_1',
    and replaces remaining hyphens with underscores, keeping the extension.

    Args:
        filename: The original filename (e.g., 'ahmed-mulla-NKvXQm0L6nY-unsplash (1).jpg').
        output_format: The desired output format extension (e.g. 'png', 'jpg').

    Returns:
        str: The cleaned filename (e.g., 'ahmed_mulla_NKvXQm0L6nY_1.jpg').
    """
    path = Path(filename)
    stem = path.stem
    suffix = path.suffix

    # 1. Remove '-unsplash', '_unsplash' or 'unsplash' at the end, 
    # preserving any trailing parenthesized index like ' (1)' or '(1)'
    # Example: 'name-unsplash (1)' -> 'name (1)'
    cleaned_stem = re.sub(r"[-_]?unsplash\s*(\(\d+\))?$", r"\1", stem, flags=re.IGNORECASE)

    # 2. Convert parenthesized index numbers like '(1)' or ' (1)' to '_1'
    # Example: 'name (1)' -> 'name_1'
    cleaned_stem = re.sub(r"\s*\((\d+)\)", r"_\1", cleaned_stem)

    # 3. Replace remaining hyphens with underscores
    cleaned_stem = cleaned_stem.replace("-", "_")

    # 4. Clean up any consecutive underscores (e.g. '__' -> '_')
    cleaned_stem = re.sub(r"_+", "_", cleaned_stem)

    # Reconstruct extension
    if output_format:
        new_suffix = f".{output_format.lower()}"
    else:
        new_suffix = suffix.lower()

    if new_suffix == ".jpeg":
        new_suffix = ".jpg"

    return f"{cleaned_stem}{new_suffix}"


def resize_image(image: Image.Image, max_size: int) -> Image.Image:
    """Resizes an image keeping aspect ratio so its longest edge is at most max_size.

    If the image is already smaller than max_size on both dimensions,
    it is returned unmodified to prevent upscaling artifacts.

    Args:
        image: The source PIL Image object.
        max_size: The maximum allowed dimension for the longer edge.

    Returns:
        Image.Image: The resized (or original) PIL Image.
    """
    width, height = image.size
    longest_edge = max(width, height)

    if longest_edge <= max_size:
        return image

    ratio = max_size / longest_edge
    new_width = int(width * ratio)
    new_height = int(height * ratio)

    # Use High quality resampling (LANCZOS)
    return image.resize((new_width, new_height), Image.Resampling.LANCZOS)


def process_image(
    input_path: Path,
    output_dir: Path,
    max_size: int,
    quality: int,
    overwrite: bool,
    output_format: str = "",
    max_kb: int = 0,
) -> Optional[Path]:
    """Processes a single image file (resize + rename + format convert + smart compress).

    Args:
        input_path: Path to the input image file.
        output_dir: Path to the output directory.
        max_size: The maximum allowed size in pixels for the longer edge.
        quality: Image compression quality (1-100).
        overwrite: If True, overwrites existing output file.
        output_format: The desired output format (e.g. 'png', 'jpg').
        max_kb: Maximum allowed file size in KB. If 0, limits to input file size.

    Returns:
        Optional[Path]: The path to the saved image, or None if skipped/failed.
    """
    try:
        new_name = clean_filename(input_path.name, output_format)
        output_path = output_dir / new_name

        if output_path.exists() and not overwrite:
            print(f"[SKIP] Đã tồn tại: {output_path.name}")
            return None

        # Open and process the image
        with Image.open(input_path) as img:
            original_size = img.size
            resized_img = resize_image(img, max_size)
            new_size = resized_img.size

            # Ensure output directory exists
            output_dir.mkdir(parents=True, exist_ok=True)

            # Determine format
            if output_format:
                save_format = output_format.upper()
                if save_format == "JPG":
                    save_format = "JPEG"
            else:
                save_format = img.format if img.format else "JPEG"

            # Handle RGBA to RGB conversion for JPEGs (JPEG doesn't support transparency)
            if save_format in ("JPEG", "MPO") and resized_img.mode in ("RGBA", "LA", "P"):
                resized_img = resized_img.convert("RGB")

            # Try saving the image first
            resized_img.save(
                output_path,
                format=save_format,
                quality=quality,
                optimize=True,
            )

            # Get file sizes for check
            input_bytes = input_path.stat().st_size
            output_bytes = output_path.stat().st_size
            limit_bytes = max_kb * 1024 if max_kb > 0 else input_bytes

            note = ""
            # If the size exceeds the limit, compress it again with 0.9 and 0.8 quality scale
            if output_bytes > limit_bytes:
                # Attempt with 0.9 quality
                q_90 = int(quality * 0.9)
                resized_img.save(
                    output_path,
                    format=save_format,
                    quality=q_90,
                    optimize=True,
                )
                output_bytes = output_path.stat().st_size
                current_quality = q_90
                note = f" (Nén lại q={q_90})"

                # If still too large, attempt with 0.8 quality
                if output_bytes > limit_bytes:
                    q_80 = int(quality * 0.8)
                    resized_img.save(
                        output_path,
                        format=save_format,
                        quality=q_80,
                        optimize=True,
                    )
                    output_bytes = output_path.stat().st_size
                    current_quality = q_80
                    note = f" (Nén lại q={q_80})"

            print(
                f"[OK] {input_path.name} -> {output_path.name}{note} | "
                f"{original_size[0]}x{original_size[1]} -> {new_size[0]}x{new_size[1]} | "
                f"{input_bytes / 1024:.1f}KB -> {output_bytes / 1024:.1f}KB"
            )
            return output_path

    except Exception as e:
        print(f"[ERROR] Không thể xử lý {input_path.name}: {e}")
        return None


def main() -> None:
    """Main execution function."""
    args = parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    if not input_dir.exists():
        print(f"[ERROR] Thư mục đầu vào không tồn tại: {input_dir}")
        sys.exit(1)

    # Supported image extensions
    valid_extensions = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".bmp", ".jfif"}

    # Find all matching files
    image_files = [
        p for p in input_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in valid_extensions
    ]
    image_files.sort()

    if not image_files:
        print(f"[WARN] Không tìm thấy ảnh hợp lệ nào trong {input_dir}")
        return

    print(f"[INFO] Tìm thấy {len(image_files)} ảnh trong '{input_dir}'")
    print(f"[INFO] Bắt đầu xử lý (max_size={args.max_size}px, quality={args.quality})...")
    print("=" * 60)

    success_count = 0
    total_saved_bytes = 0
    total_original_bytes = 0

    for img_path in image_files:
        orig_size = img_path.stat().st_size
        total_original_bytes += orig_size

        rel_dir = img_path.parent.relative_to(input_dir)
        curr_output_dir = output_dir / rel_dir

        saved_path = process_image(
            input_path=img_path,
            output_dir=curr_output_dir,
            max_size=args.max_size,
            quality=args.quality,
            overwrite=args.overwrite,
            output_format=args.output_format,
            max_kb=args.max_kb,
        )

        if saved_path:
            success_count += 1
            total_saved_bytes += saved_path.stat().st_size
        else:
            total_saved_bytes += orig_size  # Fallback for compression stats if skipped

    print("=" * 60)
    print("=== TỔNG KẾT ===")
    print(f"Đã xử lý thành công: {success_count}/{len(image_files)} ảnh")
    print(f"Thư mục lưu kết quả: '{output_dir}'")
    if success_count > 0:
        ratio = (1 - (total_saved_bytes / total_original_bytes)) * 100
        print(f"Tổng dung lượng: {total_original_bytes / 1024 / 1024:.2f}MB -> {total_saved_bytes / 1024 / 1024:.2f}MB")
        print(f"Dung lượng tiết kiệm được: {ratio:.1f}%")


if __name__ == "__main__":
    main()
