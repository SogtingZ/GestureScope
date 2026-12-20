#!/usr/bin/env python3
"""Regenerate build_info.h from an exact sketch snapshot.

Run before compiling with standalone Arduino IDE:
    python tools/prepare_build_info.py
    python tools/prepare_build_info.py path/to/sketch
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from gesture_scope.build_service import DEFAULT_SKETCH, manifest_identity, prepare_build_header  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="为 Gesture Scope 观测草图生成构建标识头文件")
    parser.add_argument("sketch", nargs="?", default=str(DEFAULT_SKETCH))
    args = parser.parse_args()
    before = manifest_identity(args.sketch)
    after = prepare_build_header(args.sketch)
    if before["build_id"] != after["build_id"]:
        raise SystemExit("源文件在计算期间发生变化，请重试")
    print(f"sketch: {after['sketch_dir']}")
    print(f"files:  {after['file_count']}")
    print(f"build:  {after['build_id']}")
    print(f"sha256: {after['manifest_sha256']}")
    print("已写入 build_info.h。独立 Arduino IDE 需重新编译并上传后，板卡自报构建才可能更新。")


if __name__ == "__main__":
    main()

