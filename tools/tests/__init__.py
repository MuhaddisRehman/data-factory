"""The factory's own tests. They choose each program's PATH themselves, so Handoff must not add the
real user's bin folders to it (see tools/factory/paths.py)."""
import os

os.environ.setdefault("HANDOFF_FIXED_PATH", "1")
