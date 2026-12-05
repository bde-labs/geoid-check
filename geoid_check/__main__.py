"""Entry point: python3 -B -m geoid_check."""

import sys

from .cli import main

sys.exit(main(sys.argv[1:]))
