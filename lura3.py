"""Convenient Lura 3.0 launcher; the v2 entry point remains in its original file."""
from pathlib import Path
import runpy

runpy.run_path(str(Path(__file__).resolve().with_name("lura-1_1.py")), run_name="__main__")
