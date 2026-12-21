"""The factory's own tests. They choose each program's PATH themselves, so Handoff must not add the
real user's bin folders to it (see tools/factory/paths.py). They also never write into the real
user's Handoff settings folder: unless a test picks its own, it is a throwaway one."""
import os
import tempfile

os.environ.setdefault("HANDOFF_FIXED_PATH", "1")
os.environ.setdefault("HANDOFF_HOME", tempfile.mkdtemp(prefix="handoff-tests-home-"))
