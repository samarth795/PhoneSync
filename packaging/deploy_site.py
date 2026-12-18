"""Deploy site/ to Cloudflare Pages project getphonesync via Muse connector."""
import base64, json, subprocess, pathlib, sys
from blake3 import blake3

PROJECT = "getphonesync"
site = pathlib.Path(__file__).resolve().parent.parent / "site"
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

def run(code):
    r = subprocess.run(["/opt/hatch/bin/cloudflare", "execute",
                        "--arguments-json", json.dumps({"code": code})],
                       capture_output=True, text=True)
    out = r.stdout.strip()
    print(out[-600:], flush=True)
    return json.loads(out)

res = run(f"""async () => {{
  const accounts = await cloudflare.request({{method:"GET", path:"/accounts"}});
  const accountId = accounts.result[0].id;
  const projects = await cloudflare.request({{method:"GET", path:`/accounts/${{accountId}}/pages/projects`}});
  let proj = projects.result.find(p=>p.name==="{PROJECT}");
  if (!proj) {{
    const created = await cloudflare.request({{method:"POST", path:`/accounts/${{accountId}}/pages/projects`, body:{{name:"{PROJECT}", production_branch:"main"}}}});
    proj = created.result;
  }}
  const tok = await cloudflare.request({{method:"GET", path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/upload-token`}});
  return {{accountId, jwt: tok.result.jwt, subdomain: proj.subdomain}};
}}""")
info = json.loads(res["content"][0]["text"])
accountId, jwt, subdomain = info["accountId"], info["jwt"], info["subdomain"]
print("project:", PROJECT, "subdomain:", subdomain, flush=True)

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

manifest = {a["path"]: a["hash"] for a in assets}
code = f"""async () => {{
  const jwt={json.dumps(jwt)}; const accountId={json.dumps(accountId)};
  const manifest={json.dumps(manifest)};
  await cloudflare.request({{method:"POST",path:"/pages/assets/upsert-hashes",body:{{hashes:Object.values(manifest)}},headers:{{Authorization:`Bearer ${{jwt}}`}}}});
  const form=new FormData();
  form.append("manifest",JSON.stringify(manifest));
  form.append("branch","main");
  const dep=await cloudflare.request({{method:"POST",path:`/accounts/${{accountId}}/pages/projects/{PROJECT}/deployments`,body:form}});
  return {{url:dep.result.url, production:"https://{subdomain}"}};
}}"""
run(code)
print("DONE https://" + subdomain)
