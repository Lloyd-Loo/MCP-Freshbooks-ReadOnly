"""Run from the locked virtual environment with python -I -B launch.py."""
import logging
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
os.umask(0o077)
# Never use a project's .env, proxy, or transport settings.
os.chdir("/")
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
for name in list(os.environ):
    if name.startswith(("FASTMCP_", "FRESHBOOKS_", "APIFY_", "ACTOR_")) or name == "SSLKEYLOGFILE":
        del os.environ[name]
logging.disable(logging.CRITICAL)

if __name__ == "__main__":
    if sys.argv[1:] == ["connect"]:
        from mcp_freshbooks.auth import connect
        connect()
    elif len(sys.argv) == 1:
        from mcp_freshbooks.server import mcp
        mcp.run(transport="stdio")
    else:
        raise SystemExit("Usage: launch.py [connect]")
