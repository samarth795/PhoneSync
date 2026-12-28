"""Publish a PhoneSync release to getphonesync.pages.dev in few steps.

1. Deploy site + worker with a temporary UPLOAD_SECRET (one Cloudflare
   execute call: project config + asset check/upload + deployment).
2. Upload the 4 bundles from ~/workspace/phonesync-build/dist as 20MiB
   KV parts via PUT /api/upload-part (curl; no Cloudflare API calls).
3. Verify live HEAD content-lengths match local files.
4. Redeploy without the secret (one execute call) and verify the upload
   endpoint returns 403 while downloads still return 200.

Usage: .venv/bin/python packaging/publish_release.py
"""

from __future__ import annotations

import base64
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

from blake3 import blake3

ROOT = Path(__file__).resolve().parent.parent
DIST = Path.home() / "workspace" / "phonesync-build" / "dist"
PROJECT = "getphonesync"
KV_TITLE = "phonesync-downloads"
PART_SIZE = 20 * 1024 * 1024
BUNDLES = [
    "PhoneSync-Setup.exe",
    "PhoneSync-Windows.zip",
    "PhoneSync.dmg",
    "PhoneSync-macOS.zip",
]
SITE_FILES = [
    ("index.html", "text/html; charset=utf-8"),
    ("icon.svg", "image/svg+xml"),
    ("dashboard.webp", "image/webp"),
    ("seasons.webp", "image/webp"),
    ("PhoneSync-Control-Beta-Windows.zip", "application/zip"),
]


def _execute(code: str) -> dict:
    result = subprocess.run(
        ["/opt/hatch/bin/cloudflare", "execute",
         "--arguments-json", json.dumps({"code": code})],
        capture_output=True, text=True,
    )
    print(result.stdout.strip()[:200], flush=True)
    if result.returncode != 0:
        print(result.stderr.strip()[:500], flush=True)
        raise SystemExit("cloudflare execute failed (approval declined/timed out?)")
    return json.loads(json.loads(result.stdout)["content"][0]["text"])


def _assets() -> list[dict]:
    assets = []
    for name, content_type in SITE_FILES:
        data = (ROOT / "site" / name).read_bytes()
        b64 = base64.b64encode(data).decode()
        ext = name.rsplit(".", 1)[1]
        assets.append({
            "path": "/" + name,
            "hash": blake3((b64 + ext).encode()).hexdigest()[:32],
            "base64": b64,
            "contentType": content_type,
        })
    return assets


def deploy(upload_secret: str, *, upload_assets: bool = True) -> None:
    """Config + (missing assets) + deployment, as few execute calls as
    argument-size limits allow (asset bodies go one per call)."""
    assets = _assets()
    manifest = {a["path"]: a["hash"] for a in assets}
    worker_code = (ROOT / "site" / "_worker.js").read_text()
    info = _execute(f"""async () => {{
      const accounts = await cloudflare.request({{method:"GET", path:"/accounts"}});
      const accountId = accounts.result[0].id;
      const namespaces = await cloudflare.request({{method:"GET", path:`/accounts/${{accountId}}/storage/kv/namespaces?per_page=100`}});
      let ns = namespaces.result.find(n=>n.title==="{KV_TITLE}");
      if (!ns) {{
        const created = await cloudflare.request({{method:"POST", path:`/accounts/${{accountId}}/storage/kv/namespaces`, body:{{title:"{KV_TITLE}"}}}});
        ns = created.result;
      }}
      const secret = {json.dumps(upload_secret)};
      const cfg = {{
        compatibility_date: "2026-12-01",
        kv_namespaces: {{ DOWNLOADS_KV: {{ namespace_id: ns.id }} }},
        env_vars: secret ? {{ UPLOAD_SECRET: {{ type: "secret_text", value: secret }} }} : {{}},
      }};
      await cloudflare.request({{method:"PATCH", path:`/accounts/${{accountId}}/pages/projects/{PROJECT}`,
        body:{{ deployment_configs: {{ production: cfg, preview: cfg }} }}}});
      const tok = await cloudflare.request({{method:"GET", path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/upload-token`}});
      const jwt = tok.result.jwt;
      const missing = await cloudflare.request({{method:"POST",path:"/pages/assets/check-missing",
        body:{{hashes:{json.dumps([a["hash"] for a in assets])}}},
        headers:{{Authorization:`Bearer ${{jwt}}`}}}});
      return {{accountId, jwt, missing: missing.result}};
    }}""")
    account_id, jwt, missing = info["accountId"], info["jwt"], info["missing"]
    if upload_assets:
        for asset in assets:
            if asset["hash"] not in missing:
                continue
            _execute(f"""async () => {{
              const jwt = {json.dumps(jwt)}; const a = {json.dumps(asset)};
              await cloudflare.request({{method:"POST",path:"/pages/assets/upload",
                headers:{{Authorization:`Bearer ${{jwt}}`}},
                body:[{{key:a.hash,value:a.base64,metadata:{{contentType:a.contentType}},base64:true}}]}});
              return {{uploaded: a.path}};
            }}""")
    _execute(f"""async () => {{
      const jwt = {json.dumps(jwt)}; const accountId = {json.dumps(account_id)};
      const manifest = {json.dumps(manifest)};
      await cloudflare.request({{method:"POST",path:"/pages/assets/upsert-hashes",
        body:{{hashes:Object.values(manifest)}},headers:{{Authorization:`Bearer ${{jwt}}`}}}});
      const form = new FormData();
      form.append("manifest", JSON.stringify(manifest));
      form.append("branch", "main");
      form.append("_worker.js", new Blob([{json.dumps(worker_code)}],
        {{type:"application/javascript+module"}}), "_worker.js");
      const dep = await cloudflare.request({{method:"POST",
        path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/deployments`, body:form}});
      return {{url: dep.result.url}};
    }}""")


def curl(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["curl", "-s", *args], capture_output=True, text=True)


def upload_bundles(secret: str) -> None:
    for name in BUNDLES:
        path = DIST / name
        data = path.read_bytes()
        parts = [data[i:i + PART_SIZE] for i in range(0, len(data), PART_SIZE)]
        for index, part in enumerate(parts):
            tmp = Path(f"/tmp/ps-part-{index}")
            tmp.write_bytes(part)
            res = curl([
                "-X", "PUT",
                "-H", f"x-upload-secret: {secret}",
                "--data-binary", f"@{tmp}",
                f"https://getphonesync.pages.dev/api/upload-part?name={name}&index={index}",
            ])
            tmp.unlink(missing_ok=True)
            if '"ok":true' not in res.stdout.replace(" ", ""):
                raise SystemExit(f"part upload failed {name}#{index}: {res.stdout[:200]}")
            print(f"uploaded {name} part {index + 1}/{len(parts)}", flush=True)
        manifest = json.dumps({"size": len(data), "partSize": PART_SIZE})
        res = curl([
            "-X", "PUT",
            "-H", f"x-upload-secret: {secret}",
            "--data-binary", manifest,
            f"https://getphonesync.pages.dev/api/upload-part?name={name}&manifest=1",
        ])
        if '"ok":true' not in res.stdout.replace(" ", ""):
            raise SystemExit(f"manifest upload failed {name}: {res.stdout[:200]}")
        print(f"manifest {name} size={len(data)}", flush=True)


def verify_downloads() -> None:
    for name in BUNDLES:
        local = (DIST / name).stat().st_size
        res = curl(["-sI", f"https://getphonesync.pages.dev/download/{name}"])
        length = None
        for line in res.stdout.splitlines():
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
        status = "OK" if length == local else "MISMATCH"
        print(f"{status} {name} live={length} local={local}", flush=True)
        if length != local:
            raise SystemExit(f"download verification failed for {name}")


def main() -> None:
    for name in BUNDLES:
        if not (DIST / name).is_file():
            raise SystemExit(f"missing bundle {DIST / name}; build first")
    secret = secrets.token_urlsafe(32)
    print("== deploy with temporary upload secret", flush=True)
    deploy(secret)
    print("== upload bundles", flush=True)
    upload_bundles(secret)
    print("== verify downloads", flush=True)
    verify_downloads()
    print("== redeploy without secret (cleanup)", flush=True)
    deploy("", upload_assets=False)
    # Secret removal can lag behind the deployment. Probe with a harmless
    # name (never a real bundle: if the old secret is still active for a
    # few seconds, the probe must not overwrite a published part) and
    # wait until the endpoint refuses uploads again.
    code = ""
    for _ in range(72):  # secret removal can lag several minutes
        res = curl([
            "-X", "PUT", "-H", f"x-upload-secret: {secret}",
            "--data-binary", "x",
            "https://getphonesync.pages.dev/api/upload-part"
            "?name=__cleanup_probe__&index=0",
            "-o", "/dev/null", "-w", "%{http_code}",
        ])
        code = res.stdout.strip()
        if code == "403":
            break
        time.sleep(5)
    print(f"upload endpoint after cleanup: HTTP {code}", flush=True)
    if code != "403":
        raise SystemExit("upload secret still active after cleanup deploy")
    verify_downloads()
    print("PUBLISHED https://getphonesync.pages.dev", flush=True)


if __name__ == "__main__":
    sys.exit(main())
