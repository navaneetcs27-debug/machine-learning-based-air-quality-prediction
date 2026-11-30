"""End-to-end verification script against live Uvicorn server."""

import json
import os
import site
import subprocess
import sys
import time
import urllib.request

base_dir_init = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
venv_site = os.path.join(base_dir_init, ".venv", "Lib", "site-packages")
if os.path.isdir(venv_site) and venv_site not in sys.path:
    site.addsitedir(venv_site)


def main():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    py_exe = sys.executable
    port = 8011
    base_url = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([venv_site, base_dir, env.get("PYTHONPATH", "")])
    proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=base_dir,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited early with code {proc.returncode}")
            try:
                with opener.open(f"{base_url}/api/health", timeout=2) as r:
                    health = json.loads(r.read().decode())
                    print("HEALTH:", health, flush=True)
                    assert health["status"] == "ok"
                    assert health["models_ready"] is True
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("Server did not respond in time")

        endpoints = [
            "/",
            "/css/style.css",
            "/js/app.js",
            "/js/charts.js",
            "/api/nodes",
            "/api/pipeline/summary",
            "/api/models/evaluation",
            "/api/hardware/spec",
            "/api/telemetry/logs",
        ]
        for ep in endpoints:
            with opener.open(base_url + ep, timeout=5) as r:
                body = r.read()
                assert r.status == 200
                print(f"GET {ep:25s} -> {r.status} ({len(body)} bytes)", flush=True)

        for tag, ov in [
            ("node_default", None),
            ("override", {"pm25": 240, "pm10": 410, "co": 4.2, "nox": 110, "nh3": 60, "temperature": 14.0, "humidity": 86.0, "pressure": 1014.0}),
        ]:
            payload = {"node_id": "NODE_KP3_01", "model_name": "xgboost", "override_current": ov}
            req = urllib.request.Request(
                f"{base_url}/api/forecast",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=5) as r:
                fc = json.loads(r.read().decode())
                assert len(fc["forecast"]["predictions"]["xgboost"]) == 24
                assert len(fc["forecast"]["predictions"]["random_forest"]) == 24
                assert len(fc["forecast"]["predictions"]["lstm"]) == 24
                print(
                    f"POST /api/forecast ({tag}) -> current_aqi={fc['current']['cpcb']['aqi']} | "
                    f"+1h xgb={fc['forecast']['predictions']['xgboost'][0]}, "
                    f"rf={fc['forecast']['predictions']['random_forest'][0]}, "
                    f"lstm={fc['forecast']['predictions']['lstm'][0]}",
                    flush=True,
                )

        cases = [
            ("valid", {"node_id": "NODE_KP3_01", "pm25": 115, "pm10": 210, "co": 2.5, "nox": 65, "nh3": 40, "temperature": 20, "humidity": 68, "pressure": 1012}, "VALID"),
            ("spike", {"node_id": "NODE_KP3_01", "pm25": 480, "pm10": 210, "co": 2.5, "nox": 65, "nh3": 40, "temperature": 20, "humidity": 68, "pressure": 1012}, "LOF_FLAGGED"),
            ("bad", {"node_id": "NODE_KP3_01", "pm25": -15, "pm10": 210, "co": 2.5, "nox": 65, "nh3": 40, "temperature": 20, "humidity": 130, "pressure": 1012}, "REJECTED"),
        ]
        for label, pkt, expected_status in cases:
            req = urllib.request.Request(
                f"{base_url}/api/telemetry",
                data=json.dumps(pkt).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with opener.open(req, timeout=5) as r:
                res = json.loads(r.read().decode())
                print(f"POST /api/telemetry ({label}) -> status={res['status']} (expected {expected_status})", flush=True)
                assert res["status"] == expected_status

        print("\nALL END-TO-END CHECKS PASSED.", flush=True)
    finally:
        proc.kill()
        proc.wait(timeout=5)


if __name__ == "__main__":
    main()
