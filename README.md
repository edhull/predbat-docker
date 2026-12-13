# Predbat Home Assistant Add-on Container Build

![Predbat Docker](./misc/predbat-docker.png)

This repository builds on the fantastic work of [nipar44](https://hub.docker.com/r/nipar44/predbat_addon) and automates the build/push of container builds of Predbat as they are released.

This image is particularly suited to those who are running Home Assistant in a container and cannot natively install Predbat as an addon. An optional Predbat helm chart is also provided for those looking to deploy Predbat alongside an existing Home Assistant deployment in a kubernetes cluster.

The builds are hosted in the Github container registry, available for anyone and are created using the appropriate `dockerfile.OS` for each distribution.

All credit for the [predbat & predbat_addon](https://github.com/springfall2008/batpred) goes to Trefor Southwell

## TLDR

```bash
docker run -d --name predbat \
  -v /path/to/local/config:/config \
  -v /etc/localtime:/etc/localtime \
  ghcr.io/edhull/predbat:latest
```
...where /path/to/local/config contains a valid apps.yaml file appropriate for your inverter/battery.

Example apps.yaml configuration can be found at https://github.com/springfall2008/batpred/tree/main/templates

---

## Available Builds and Linux Distributions

The following options are available:  
- **Noble**: A standard version closely aligned with the Predbat addon for Home Assistant.  
- **Alpine** and **Slim**: Lightweight versions optimized to reduce size.

---

## Key Notes

- Modifications are limited to the run and startup scripts, which serve as a transport mechanism for running the Predbat application.  
- The core application files remain unaltered.  
- Any Predbat-related issues should be reported in the [[Predbat GitHub repository](https://github.com/springfall2008/batpred)].

---

## Installation

You can run each build either as a self-contained Docker container or with mounted bind points for easy access to configuration files and logs.  

By default, the container operates in the root Docker context. This can be customized during installation by specifying the `predbat` user within the command or the Docker Compose file.

---

### Command-Line Installation with Mount Points

```bash
docker run -d --name predbat \
  -v /path/to/local/config:/config \
  -v /etc/localtime:/etc/localtime \
  ghcr.io/edhull/predbat:latest
```

## Steps:

1. Replace /path/to/local/config with the full path to your local configuration directory.
2. Replace tag with the desired version of the image (e.g., alpine-latest or noble).

## Docker Compose
For a more structured and easily repeatable setup, use a docker-compose.yml file.

```yaml
services:
  predbat:
    container_name: predbat
    image: ghcr.io/edhull/predbat:latest
    restart: unless-stopped
    ports:
      - 5052:5052
    user: predbat
    volumes:
      - /path/to/local/config:/config:rw
      - /etc/localtime:/etc/localtime:ro
```

## Automated tests

The `automated-testing` workflow runs on pull requests and pushes to `main`. It validates
GitHub Actions, shell and Python scripts, Renovate configuration, and four Helm
chart configurations with Kubernetes schema checks. Image-related changes also
build and test all three distributions on AMD64, ARM64, and ARMv7. AMD64 and ARM64
use native runners; ARMv7 uses QEMU on an ARM64 runner.

The Alpine and Slim images install native runtime libraries for source-built
Python dependencies, including Pillow's image codecs and fonts on ARMv7.

Each final image is checked for dependency consistency, Python imports, NumPy
operations, Matplotlib PNG rendering, application files, architecture, version
labels, non-root execution, and write access to `/config`. Entrypoint tests use an
isolated Docker volume and a controlled replacement for `startup.py` to verify
first-run setup, the template configuration gate, restart after an application
failure, and preservation of user configuration. These tests disable networking;
they do not connect to Home Assistant or control an inverter.

The release workflow runs the same checks against each uploaded architecture
image by digest, including ARMv7, before creating the combined version and
`latest` tags. It verifies that the combined manifests contain all three expected
architectures before creating the GitHub release. Individual architecture tags
are uploaded before testing so that the tests validate the actual registry image.

### Versioned release runs

[`check-predbat-release.yml`](./.github/workflows/check-predbat-release.yml) checks
upstream releases daily at 00:00 UTC, and can also be run manually. When the latest
stable tag differs from `predbat_version.txt`, it dispatches
[`docker-image.yml`](./.github/workflows/docker-image.yml) on `main` with that exact
tag as the required `predbat_version` input. Build runs appear in Actions history
as **Build Predbat v10.0.2**, for example. Unchanged releases only produce a checker
run and a summary saying that no build is needed.

To check for the latest release manually, run **Check Predbat releases**. To request
a specific published stable release, run **Predbat container releases** and supply
its tag. The build validates that release and skips it if the version is already
recorded. Only the checker job has `actions: write` to dispatch builds; it uses the
existing `GITHUB_TOKEN` without an additional secret.

Image publishing and GitHub releases are restricted to `refs/heads/main`, including
manual runs. Pushing a feature branch does not trigger publishing. Open a pull
request or manually run `automated-testing` to test a feature branch; its images
are loaded into the runner's local Docker engine with publishing disabled.

### Pre-commit checks

Install the local hooks once per checkout:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
pre-commit install
pre-commit run --all-files
```

The hooks check merge conflicts, large files, JSON/YAML, Python syntax, shell
scripts, GitHub Actions, and the short offline regression tests (including release
detection and dispatch). Helm templates
are excluded from raw YAML parsing and validated after rendering in CI. Hook
environments are downloaded on their first run and then reused. CI runs the same
hooks; image builds and Kubernetes schema downloads run in separate jobs.

### Maintaining test versions

Helm, kubeconform, Kubernetes schemas, and the Renovate validator read their shared
versions from [`.test-tools.json`](./.test-tools.json). Renovate tracks those entries
using their declared upstream source. Hook revisions are managed in
[`.pre-commit-config.yaml`](./.pre-commit-config.yaml), with Renovate's pre-commit
manager enabled. Python test dependencies are pinned in
[`requirements-test.txt`](./requirements-test.txt), where Renovate's standard pip
manager detects them. This file lives at the repository root because the
recommended preset ignores dependency files under `tests/`.

Sample release tags in the regression tests are fixed inputs for testing release
selection. They are documented constants and are intentionally outside Renovate's
dependency matching. `TEST_PYTHON_VERSION` in the workflow remains an explicit
interpreter compatibility target to update alongside the Python base images.

Run the offline startup and manifest tests locally with:

```bash
python3 -m unittest discover -s tests -v
```

To check charts, install Helm and kubeconform, then run:

```bash
python3 -m pip install -r requirements-test.txt
python3 tests/check_chart.py
```

To validate a local or downloaded image using Docker:

```bash
python3 tests/smoke_image.py ghcr.io/edhull/predbat:v10.0.0-amd64 \
  --pull --platform linux/amd64 --version v10.0.0
```

Use the appropriate image tag, version, and platform for the build being tested.
The first startup test can take around 30 seconds while the real entrypoint waits
for its template configuration to change.
