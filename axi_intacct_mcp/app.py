# Importing the registry module triggers each @mcp.tool decorator so the
# server exposes the full tool set before mcp.run() starts.
from . import tool_registry as _tool_registry
from .config import missing_credentials
from .server import mcp


def main() -> int:
    missing = missing_credentials()
    if missing:
        print(f"Error: Missing Intacct credentials: {', '.join(missing)}")
        print("Copy .env.template to .env and fill in all values.")
        return 1
    mcp.run()
    return 0
