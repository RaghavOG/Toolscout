# Releasing

## Once

1. Create accounts on https://pypi.org and https://test.pypi.org, with two-factor sign-in.
2. On each, under account settings > Publishing, add a pending trusted publisher:

   | Field | Value |
   |---|---|
   | PyPI project name | `toolscout` |
   | Owner | `RaghavOG` |
   | Repository | `Toolscout` |
   | Workflow | `release.yml` |
   | Environment | `pypi` on PyPI, `testpypi` on TestPyPI |

3. In the GitHub repository, under Settings > Environments, create `pypi` and `testpypi`.

A pending publisher does not reserve the name until the first upload.

## Each release

1. Raise `version` in `pyproject.toml`, commit and push, and wait for CI to pass.
2. Trial run: Actions > Release > Run workflow. This publishes to TestPyPI.
3. Tag and push:

   ```powershell
   git tag v0.3.0
   git push origin v0.3.0
   ```

A version number can be uploaded only once. Publishing makes the code public, even if the repository is private.

## Test Linux locally

```powershell
docker build -f Dockerfile.test --build-arg PYTHON=3.12 .
```

## Documentation site

The site is built from `docs/` and `mkdocs.yml` with [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/).

Preview while writing:

```powershell
python -m pip install -e ".[docs]"
mkdocs serve
```

`.github/workflows/docs.yml` builds it on every push and pull request with `--strict`, so a broken link fails the
build, and publishes it from `main` to https://raghavog.github.io/Toolscout/.

To turn publishing on once: in the repository, **Settings > Pages > Build and deployment > Source: GitHub Actions**.
GitHub Pages needs a public repository on a free plan (a paid plan allows a private one).
