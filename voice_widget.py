import sys

from main import main


if __name__ == "__main__":
    if "--voice" not in sys.argv:
        sys.argv.append("--voice")
    main()
