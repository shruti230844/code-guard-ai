# Security notes and accepted risks

## Accepted risk: chromadb 1.5.9 server-side advisories (decided 2026-11-29 by the author)

`pip-audit` (in `.github/workflows/security.yml`) reports four advisories for `chromadb==1.5.9`. On 2026-11-29, 1.5.9 was the newest release on PyPI and every advisory lists it as affected, with no fixed version.

| Advisory | Alias | What it is |
|---|---|---|
| PYSEC-2026-311 | CVE-2026-45829, GHSA-f4j7-r4q5-qw2c | Pre-authentication code injection in the Chroma **HTTP server** (malicious model repository with `trust_remote_code`) |
| PYSEC-2026-3813 | CVE-2026-45830, GHSA-2wm9-hf6c-p5cr | Missing tenant authorization in the Chroma **server**: authenticated users can access any tenant's collections |
| PYSEC-2026-3814 | CVE-2026-45833, GHSA-36p7-vc44-83pf | Authenticated code injection in the Chroma **server** |
| PYSEC-2026-3815 | CVE-2026-45831, GHSA-xph7-9rjv-w5fr | `SimpleRBACAuthorizationProvider` ignores which tenant, database or collection a permission applies to |

Source: OSV (`https://api.osv.dev/v1/vulns/<id>`), checked 2026-11-29.

**Why the risk is acceptable for this project:** all four need network access to a running Chroma **server**, and this project never exposes one.
- **Local development (`.venv`):** Chroma runs embedded (`CHROMA_MODE=persistent`), so there is no server and no listening port.
- **Compose (dev and prod):** the `chromadb` container sits only on the internal `backend` network. `compose.prod.yaml` publishes only Caddy (80/443), and Caddy proxies only to the API. As part of this decision, `compose.dev.yaml` no longer publishes Chroma to the host (it used to bind `127.0.0.1:8001`).
- The application never sends `trust_remote_code` or model repositories to Chroma, and it uses no Chroma auth providers.

**What is still enforced:** only these four IDs are ignored (`--ignore-vuln`). Any other or new vulnerability in any dependency still fails the `pip-audit` job, and Trivy still scans the image.

**When to revisit:** as soon as chromadb publishes a fixed release. Then upgrade `chromadb` in `requirements.txt` (and the `chromadb/chroma` image tag in `compose.yaml`), remove the four `--ignore-vuln` lines, and confirm `security.yml` is green.

## Fixed: starlette advisories (2026-11-29)

`pip-audit` also reported 15 advisories for `starlette 0.38.6`, pulled in by `fastapi==0.114.2`. FastAPI was upgraded to `0.165.0`, which requires `starlette>=1.6.0` (1.10.0 installed). Verification: 63 tests pass, ruff is clean, and a live smoke test returned 200 for `/api/health`, `/api/health/ready`, `/app`, `/`, `/docs` and `/openapi.json`, plus a streamed cited answer.
