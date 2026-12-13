# Windows preflight

Recorded on 2026-12-12, Asia/Tehran.

| Check | Observed result |
| --- | --- |
| Workspace and Git | Empty directory before work. `git status --short` reported no repository. |
| Windows and capacity | Windows 10 build 19045, 8 logical processors, 25,673,121,792 bytes RAM, 6,527,528,960 bytes available on D at inspection. CIM query denied. |
| Runtimes | Python 3.13.1, Node 24.19.0, npm 11.17.0, Git 2.39.1. |
| Database tools | Native PostgreSQL 17 tools `psql`, `initdb`, `pg_ctl`, and `pg_isready` resolve. |
| Containers | `docker` unresolved in PowerShell and the standard Docker Desktop executable absent. WSL executable returned usage for `--list --verbose`. Container networking and Compose verification are blocked until the runtime is available. |
| HTTPS control | `curl.exe --max-time 12 --silent --show-error --output NUL --write-out '%{http_code}' https://fa.wikipedia.org/robots.txt` returned connection error 7 in the sandbox and Schannel error 35, `CRYPT_E_REVOCATION_OFFLINE (0x80092013)`, on the approved retry. No HTTP status on either request. |
| Crawler HTTPS client | The sandbox returned WinError 10013 for a direct Python socket. An approved retry with Python TLS verification returned HTTP 200 from ISNA and Persian Wikipedia robots endpoints, and timed out on the Ministry of Science robots endpoint. ISNA's science feed subsequently returned HTTP 200. See the [manifest](../artifacts/live-verification/manifest.json). |
| Provider configuration | The names `BRAVE_SEARCH_API_KEY`, `DATABASE_URL`, and `REDIS_URL` were absent from the inspected process environment. |

Verify virtualization and Windows edition, then follow Docker Desktop's Windows requirements. Run `wsl --version`, `docker version`, and `docker compose version` after setup. Resolve certificate revocation connectivity without turning off TLS checks. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)
