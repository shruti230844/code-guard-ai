# Deployment

## 1. Local development on Windows (Podman)

1. **Install** Git for Windows, Podman Desktop and Ollama for Windows.
   - When Podman Desktop asks, let it create a **Podman machine** (WSL 2) with at least 2 CPUs and 4 GB RAM.
   - In Podman Desktop → Settings → Extensions, enable **Compose**. It installs a compose provider so `podman compose` works.
2. **Pull the Ollama models** in PowerShell. Ollama listens on `localhost:11434`; containers reach it as `host.containers.internal`.
   ```powershell
   ollama pull nomic-embed-text
   ollama pull llama3.2:1b
   ```
3. **Configure**: `Copy-Item .env.example .env`, then set at least:
   - `GITHUB_OWNER`, `GITHUB_REPO` and `GITHUB_BRANCH` for the repository to index.
   - `GITHUB_TOKEN`: a fine-grained, read-only token. Optional for public repos, but it raises the API rate limit.
   - For a fast hosted model: `LLM_PROVIDER=openai_compatible`, plus `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `OPENAI_MODEL`. Add `LLM_FALLBACK_PROVIDER=ollama`.
   - `JWT_SECRET`: generate one with `python -c "import secrets;print(secrets.token_urlsafe(48))"`.
4. **Start and index:**
   ```powershell
   podman compose -f compose.yaml -f compose.dev.yaml up -d --build
   podman compose -f compose.yaml -f compose.dev.yaml ps
   podman compose -f compose.yaml -f compose.dev.yaml exec api python -m scripts.index_repo --mode full
   curl http://127.0.0.1:8000/api/health/ready
   ```
5. Open http://127.0.0.1:8000/app.

**Troubleshooting**
* `api` cannot reach Ollama: run `curl http://localhost:11434/api/tags` on Windows. If that works, check `OLLAMA_BASE_URL_CONTAINER` in `.env`.
* Line-ending errors in shell scripts: run `git config --global core.autocrlf input` and re-clone. `.gitattributes` forces LF.
* Logs: `podman compose -f compose.yaml -f compose.dev.yaml logs -f api` (one JSON line per event, with `request_id`).

## 2. Live server (Linux VM + Podman + HTTPS)

**Status (2026-11-29): deployed.** The site is live at **https://repo-history-assistant.indiasouthcentral.cloudapp.azure.com** (also at `https://172-128-32-175.sslip.io`).
- **Server:** Azure for Students credit, no card. Standard_B2s, Ubuntu 24.04.5, region India South Central, because Central India had no B-series capacity for the subscription.
- **Stack:** rootless Podman 4.9.3 with `compose.yaml` + `compose.prod.yaml` (API, ChromaDB, Redis, Ollama, Caddy). The image was built on the server from commit `d8c955c`.
- **Verified:**
  - Let's Encrypt HTTPS on both names;
  - full index of 122 chunks;
  - after a reboot the stack comes back by itself (`rha.service`);
  - internal ports are closed to the internet, and anonymous API calls get 401.
- **Evidence:** `evaluation/results/deployment_2026-11-29.json`.
- **What was done differently from the steps below:**
  - The image was built on the server instead of pulled from GHCR, so no registry token is needed.
  - The free Azure DNS label replaces a bought domain.
  - The app runs as `azureuser` instead of a separate `deploy` user.
- **Updated 2026-11-29 to commit `4400db3`** (new design and landing page). The code was copied with `git archive` to `~/rha.new`, `.env` was carried over, and the image was rebuilt (`podman build`). The folders were then swapped (the old release is kept in `~/rha.prev`, the old image `d8c955c` for rollback), `API_IMAGE` updated, and the API and Caddy recreated. Data volumes and the account were unchanged.
  - **Lesson:** Caddy is declared as depending on the API, so remove `rha_caddy_1` first and `rha_api_1` second, in separate commands. Doing both at once left the site down for about 2 minutes.
- **Updated 2026-11-30 to commit `2ca28a0`** (bigger evidence budget for bug questions; `LLM_MAX_TOKENS=800` set in the server `.env`). The switch removed Caddy first and the API second, as separate commands: about 40 seconds of downtime, no errors. Data and the account were unchanged; old images were kept for rollback.
- **GitHub webhook to the live URL:** done (CHECKLIST 22). **Not done yet:** CI deploy (step 7) and backups (step 5).

**Sizing.** 2–4 vCPU, 4–8 GB RAM, 40 GB disk, Ubuntu 24.04 LTS or Fedora. Generation uses the hosted LLM; the server runs only embeddings (`nomic-embed-text`, CPU).

**VM options, checked 2026-11-29 on the providers' own pages.** Prices change often, so re-check before buying. "Not verified" means the official page did not show it.

| Provider | Plan (2 vCPU / 4 GB class) | Price / month | Student credit / free tier | Notes | Source |
|---|---|---|---|---|---|
| **Azure for Students** | Standard_B2s, Linux, Central India | ≈ US$32.70 compute ($0.0448/h); disk and public IPv4 cost extra (not verified) | **$100 credit, 12 months, no credit card**, full-time students | Closest region to India. Delete the VM, disk and IP afterwards | [Azure for Students](https://azure.microsoft.com/en-us/free/students), [Azure Retail Prices API](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Virtual%20Machines%27%20and%20armRegionName%20eq%20%27centralindia%27%20and%20armSkuName%20eq%20%27Standard_B2s%27) |
| **DigitalOcean** | Basic Droplet 4 GiB / 2 vCPU / 80 GB | US$24 (IPv4 included) | GitHub Student Pack credit commonly cited as $200 / 1 year; **not verified** on an official page | Region list (e.g. Bangalore) not verified | [DigitalOcean pricing](https://www.digitalocean.com/pricing/droplets) |
| **Hetzner Cloud** | CX23 (x86, 2 / 4 GB / 40 GB) | €5.99 excl. VAT, incl. IPv4 | none | Cheapest paid option; EU locations only; the page showed "currently unavailable" when checked | [Hetzner cost-optimized](https://www.hetzner.com/cloud/cost-optimized) |
| Oracle Cloud Always Free | A1.Flex Arm, 2 OCPU / 12 GB total | $0 within the allowance | Always Free | Arm images needed; "out of capacity" errors and idle reclamation are documented risks | [Oracle Free Tier docs](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) |
| AWS Lightsail | 4 GB / 2 vCPU / 80 GB | US$24 with IPv4 | not stated on the page | — | [Lightsail pricing](https://aws.amazon.com/lightsail/pricing/) |

**Recommendation:** use **Azure for Students (B2s, Central India)**. It needs no card, uses the student credit, has low latency from India, and costs roughly $1 a day. DigitalOcean is the fallback. **The author must approve any purchase** before deployment.

1. **DNS:** create an A record `rha.your-domain` pointing to the server IP.
2. **Harden the server** as a sudo user:
   ```bash
   sudo apt update && sudo apt -y upgrade && sudo apt -y install podman podman-compose git unattended-upgrades ufw
   sudo adduser --disabled-password deploy && sudo loginctl enable-linger deploy
   sudo ufw allow 22,80,443/tcp && sudo ufw enable
   # rootless Podman may bind 80/443:
   echo 'net.ipv4.ip_unprivileged_port_start=80' | sudo tee /etc/sysctl.d/99-rootless-ports.conf && sudo sysctl --system
   # SSH: key-only login (PasswordAuthentication no in /etc/ssh/sshd_config), then: sudo systemctl restart ssh
   ```
3. **Set up the app** as the `deploy` user:
   ```bash
   git clone https://github.com/<you>/repository-history-assistant.git ~/rha && cd ~/rha
   cp .env.example .env && nano .env
   # set: APP_ENV=production, AUTH_REQUIRED=true, ALLOW_REGISTRATION=false (after creating accounts),
   #      JWT_SECRET, ADMIN_USERNAME/ADMIN_PASSWORD, GITHUB_*, OPENAI_*, GITHUB_WEBHOOK_SECRET, CI_WEBHOOK_SECRET,
   #      DOMAIN=rha.your-domain, API_IMAGE=ghcr.io/<owner>/repository-history-assistant:<sha>
   podman login ghcr.io          # only if the package is private
   podman compose -f compose.yaml -f compose.prod.yaml up -d
   podman compose -f compose.yaml -f compose.prod.yaml exec api python -m scripts.index_repo --mode full
   ```
   Caddy gets the Let's Encrypt certificate automatically on the first HTTPS request.
4. **Start at boot:** `mkdir -p ~/.config/systemd/user && cp deploy/rha.service ~/.config/systemd/user/ && systemctl --user enable --now rha.service`.
5. **Backups:** `crontab -e` → `0 2 * * * /home/deploy/rha/deploy/backup.sh >> /home/deploy/rha/deploy/backups/backup.log 2>&1`.
   **Test a restore once** with `./deploy/restore.sh deploy/backups/<timestamp>` and record the result in CHECKLIST.md.
6. **GitHub webhook** (repository being indexed → Settings → Webhooks):
   - URL: `https://rha.your-domain/api/webhooks/github`
   - Content type: `application/json`
   - Secret: the value of `GITHUB_WEBHOOK_SECRET`
   - Events: *Pushes, Pull requests, Issues, Issue comments*

   Alternatively, or in addition, copy `.github/workflows/kb-update.yml` into that repository and add the `KB_API_URL` and `KB_WEBHOOK_SECRET` secrets.
7. **CI/CD deploy:**
   - `build.yml` pushes `ghcr.io/<owner>/repository-history-assistant:<sha>` on every push to `main`.
   - In the app repo, create the environment **production** with yourself as required reviewer.
   - Add these secrets: `DEPLOY_HOST`, `DEPLOY_USER` (deploy), `DEPLOY_SSH_KEY` (private key of a deploy-only key pair), `DEPLOY_KNOWN_HOSTS` (`ssh-keyscan <host>`) and `DEPLOY_DOMAIN`.
   - Then run **Deploy to live server** with the image tag. `deploy/deploy.sh` rolls back automatically if the new version is not healthy.

## 3. Security checklist for the live server

- [ ] `AUTH_REQUIRED=true`, `ALLOW_REGISTRATION=false` once accounts exist, and a strong `JWT_SECRET`.
- [ ] Only ports 22, 80 and 443 are open. Chroma, Redis and the API are not published, because only Caddy has `ports:`.
- [ ] Webhook secrets are set and the GitHub webhook shows green deliveries.
- [ ] `.env` has permissions 600 and is not committed. The gitleaks job is green.
- [ ] A backup cron job exists and one restore has been tested.
