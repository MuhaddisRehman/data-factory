"""The factory's own tests. They choose each program's PATH themselves, so Handoff must not add the
real user's bin folders to it (see tools/factory/paths.py). They also never write to the real
user's Handoff settings: unless a test picks its own settings folder, it gets a throwaway one."""
import atexit
import os
import shutil
import tempfile

os.environ.setdefault("HANDOFF_FIXED_PATH", "1")
if "HANDOFF_HOME" not in os.environ:
    os.environ["HANDOFF_HOME"] = tempfile.mkdtemp(prefix="handoff-tests-home-")
    atexit.register(shutil.rmtree, os.environ["HANDOFF_HOME"], ignore_errors=True)
