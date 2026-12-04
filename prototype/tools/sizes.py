#!/usr/bin/env python3
"""Entry point: see tools/pqcbench/sizes.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pqcbench.sizes import main  # noqa: E402

sys.exit(main())
