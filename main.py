from __future__ import annotations

import argparse
from pathlib import Path

from app.app import DesktopControllerApp


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DualSense couch controller for Windows")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().with_name("config.json"),
        help="Path to JSON config file",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    app = DesktopControllerApp(args.config)
    try:
        app.run()
    finally:
        app.shutdown()


if __name__ == "__main__":
    main()
