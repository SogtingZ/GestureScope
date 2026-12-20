"""Command-line entry point for the local Gesture Scope service."""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from gesture_scope.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesture Scope 本地手势信号观测台")
    parser.add_argument("--host", default="127.0.0.1", help="只应使用本机回环地址")
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if args.data_dir:
        import os

        os.environ["GESTURE_SCOPE_DATA"] = args.data_dir
    if not args.no_browser:
        def open_later() -> None:
            time.sleep(1.1)
            webbrowser.open(f"http://{args.host}:{args.port}/")

        threading.Thread(target=open_later, daemon=True).start()
    # Build the application object directly so frozen executables do not depend on
    # uvicorn dynamically importing a module name hidden from static analysis.
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()

