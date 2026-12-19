"""Deploy site/ (+ _worker.js) to Cloudflare Pages project getphonesync.

Also ensures the KV namespace `phonesync-downloads` exists and is bound to
the Pages project as DOWNLOADS_KV (bundle parts; R2 not enabled), and (when PHONESYNC_UPLOAD_SECRET is set in the
environment) sets it as a Pages env var so bundles can be uploaded once via
PUT /api/upload-bundle. Remove the secret after publishing.
"""
import base64
import json
import os
import subprocess
from pathlib import Path

from blake3 import blake3

PROJECT = "getphonesync"
KV_TITLE = "phonesync-downloads"
site = Path(__file__).resolve().parent.parent / "site"
files = [("index.html", "text/html; charset=utf-8"), ("icon.svg", "image/svg+xml"),
         ("screenshot.jpg", "image/jpeg"), ("screenshot-wifi.jpg", "image/jpeg")]
assets = []
for name, ct in files:
    data = (site / name).read_bytes()
    b64 = base64.b64encode(data).decode()
    ext = name.rsplit(".", 1)[1]
    assets.append({"path": "/" + name,
                   "hash": blake3((b64 + ext).encode()).hexdigest()[:32],
                   "base64": b64, "contentType": ct})
worker_code = (site / "_worker.js").read_text()
upload_secret = os.environ.get("PHONESYNC_UPLOAD_SECRET", "")


def run(code):
    r = subprocess.run(["/opt/hatch/bin/cloudflare", "execute",
                        "--arguments-json", json.dumps({"code": code})],
                       capture_output=True, text=True)
    out = r.stdout.strip()
    print(out[:120].replace(chr(10)," "), flush=True)
    return json.loads(out)


# 1. Account, R2 bucket, project config (R2 binding + optional upload secret), token
res = run(f"""async () => {{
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
  return {{accountId, jwt: tok.result.jwt}};
}}""")
info = json.loads(res["content"][0]["text"])
accountId, jwt = info["accountId"], info["jwt"]
print("KV namespace + binding ready", flush=True)

# 2. Upload changed assets
for a in assets:
    code = f"""async () => {{
      const jwt={json.dumps(jwt)}; const a={json.dumps(a)};
      const missing=await cloudflare.request({{method:"POST",path:"/pages/assets/check-missing",body:{{hashes:[a.hash]}},headers:{{Authorization:`Bearer ${{jwt}}`}}}});
      if (missing.result.includes(a.hash)) {{
        await cloudflare.request({{method:"POST",path:"/pages/assets/upload",headers:{{Authorization:`Bearer ${{jwt}}`}},
          body:[{{key:a.hash,value:a.base64,metadata:{{contentType:a.contentType}},base64:true}}]}});
        return "uploaded "+a.path;
      }}
      return "exists "+a.path;
    }}"""
    run(code)

# 3. Deployment with _worker.js
manifest = {a["path"]: a["hash"] for a in assets}
code = f"""async () => {{
  const jwt={json.dumps(jwt)}; const accountId={json.dumps(accountId)};
  const manifest={json.dumps(manifest)};
  await cloudflare.request({{method:"POST",path:"/pages/assets/upsert-hashes",body:{{hashes:Object.values(manifest)}},headers:{{Authorization:`Bearer ${{jwt}}`}}}});
  const form=new FormData();
  form.append("manifest",JSON.stringify(manifest));
  form.append("branch","main");
  form.append("_worker.js", new Blob([{json.dumps(worker_code)}], {{type:"application/javascript+module"}}), "_worker.js");
  const dep=await cloudflare.request({{method:"POST",path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/deployments`,body:form}});
  return {{url:dep.result.url, production:"https://getphonesync.pages.dev"}};
}}"""
run(code)
print("DONE https://getphonesync.pages.dev")
