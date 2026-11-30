"""
Application server launcher.
Runs FastAPI backend serving REST endpoints and static web dashboard.
"""

import os
import site
import sys

base_dir = os.path.dirname(os.path.abspath(__file__))
venv_site = os.path.join(base_dir, ".venv", "Lib", "site-packages")
if os.path.isdir(venv_site) and venv_site not in sys.path:
    site.addsitedir(venv_site)

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

import uvicorn

if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)

    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")

    print(f"Starting Hyperlocal Air Quality Server on http://{host}:{port}")
    uvicorn.run("backend.app:app", host=host, port=port, reload=False, log_level="info")
