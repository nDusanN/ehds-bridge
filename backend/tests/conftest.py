import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_tmp = tempfile.mkdtemp()
os.environ["APP_DB"] = str(Path(_tmp) / "bridge_test.sqlite")
os.environ["LEGACY_DB"] = str(Path(_tmp) / "legacy_test.sqlite")
os.environ["LLM_MODE"] = "mock"
os.environ["AUTO_ACCEPT"] = "false"
os.environ["VALIDATOR_JAR"] = "/nonexistent.jar"
