# Releasing lib_6107 to PyPI

Releases are published by `.github/workflows/release.yml` using **PyPI trusted publishing (OIDC)**. No API
tokens are stored in the repository or in GitHub secrets.

Flow for a pushed tag `v<version>`:

1. `verify`: `scripts/check_release.py` checks the tag, `pyproject.toml`, `[tool.commitizen]`, `__version__` and
   the CHANGELOG all agree.
2. `test`: `uv sync --locked` and `uv run python -m pytest` (gate).
3. `build`: `uv build --no-sources`, `twine check`, and a clean-venv wheel smoke test.
4. `testpypi`: publish to test.pypi.org (environment `testpypi`).
5. `pypi`: publish to pypi.org (environment `pypi`).
6. `github-release`: create a GitHub Release with the artifacts and generated notes.

A manual run (Actions -> Release -> Run workflow) with `target: testpypi` is a rehearsal: it publishes to
TestPyPI only and never to PyPI.

## One-time setup

### A. GitHub (repo `6107/frclib-6107`)

1. Settings -> Environments -> **New environment** `testpypi` (no rules).
2. **New environment** `pypi`. No required reviewer (single maintainer). Optional: under *Deployment branches and
   tags* restrict to tag pattern `v*`.

### B. test.pypi.org (a separate account from pypi.org)

1. Register at <https://test.pypi.org/account/register/> and verify the email.
2. Enable 2FA and save the recovery codes.
3. Account settings -> **Publishing** -> *Add a new pending publisher* (GitHub):
   - PyPI project name: `lib-6107`
   - Owner: `6107`, Repository: `frclib-6107`
   - Workflow name: `release.yml`
   - Environment name: `testpypi`

   The first successful upload turns the pending publisher into a regular one.

### C. pypi.org

`lib-6107` already exists on PyPI, so add the publisher to the existing project:

1. Log in (2FA enabled, recovery codes saved).
2. Project `lib-6107` -> Manage -> **Publishing** -> add a GitHub publisher:
   - Owner: `6107`, Repository: `frclib-6107`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
3. After the first successful trusted release, delete the old API token (Account settings -> API tokens) and
   `.make/pypi-token.mk` unless you want the local fallback.

## Rehearsal

1. Actions -> Release -> Run workflow -> `target: testpypi`.
2. Verify in a clean venv:

   ```bash
   pip install --pre --index-url https://test.pypi.org/simple/ \
       --extra-index-url https://pypi.org/simple/ lib-6107==<version>
   ```

   The version must not already exist on TestPyPI with different content (`skip-existing` ignores duplicates).

## Cutting a release

1. Bump with the existing scripts: `.github/skills/build-and-release/scripts/windows/bump-version.ps1`
   (runs `cz bump`, updates `pyproject.toml`, `__version__` and CHANGELOG). The version must be greater than the
   latest on PyPI.
2. Review the CHANGELOG and run `python scripts/check_release.py v<version>`.
3. Push the branch and the `v<version>` tag (`push-version-bump.ps1`).
4. Watch the Release workflow; `pypi` runs automatically after TestPyPI succeeds.
5. Verify: `pip install --pre lib-6107==<version>` in a clean venv. (`--pre` is needed because dependencies are
   RobotPy 2027 alpha builds.)

## Rollback

Never re-upload a version (PyPI forbids it). Yank the bad release on pypi.org (Manage -> Releases -> Options ->
Yank), then fix forward with the next version.

## Local fallback

`publish.ps1` / `make publish` still work with a token from the gitignored `.make/pypi-token.mk`, but the
workflow is the primary path.
