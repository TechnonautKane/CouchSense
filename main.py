from __future__ import annotations

import argparse
from pathlib import Path

from app.app import DesktopControllerApp


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CouchSense controller for Windows")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().with_name("config.json"),
        help="Path to JSON config file",
    )
    parser.add_argument("--voice", action="store_true", help="Start with the microphone overlay open")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    app = DesktopControllerApp(args.config)
    try:
        if args.voice:
            app.show_voice_widget()
        app.run()
    finally:
        app.shutdown()


if __name__ == "__main__":
    main()
