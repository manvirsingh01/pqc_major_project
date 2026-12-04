#!/usr/bin/env python3
"""Entry point: see tools/pqcbench/comm.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pqcbench.comm import main  # noqa: E402

sys.exit(main())
