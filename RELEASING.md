# Releasing

Releases are published to PyPI by GitHub Actions using [trusted publishing](https://docs.pypi.org/trusted-publishers/): PyPI trusts this repository's release workflow directly, so no API token exists to leak.

## One-time setup

1. Sign in to [pypi.org](https://pypi.org) and open **Your account > Publishing > Add a new pending publisher**.
2. Fill in: project name `senate`, owner `giisantes`, repository `senate`, workflow `release.yml`, environment `pypi`.
3. In the GitHub repository, open **Settings > Environments**, create `pypi`, and add yourself as a required reviewer, so every release waits for your approval.

## Each release

1. Update `version` in `pyproject.toml` and `__version__` in `src/senate/__init__.py`.
2. Change the version's heading in `CHANGELOG.md` from `Unreleased` to today's date.
3. Commit, tag and push:

   ```sh
   git commit -am "chore: release 0.3.0"
   git tag -a v0.3.0 -m "v0.3.0"
   git push origin main --tags
   ```

4. Approve the `pypi` deployment in the Actions tab. The workflow checks that the tag matches the version, runs the tests, builds, publishes to PyPI and creates the GitHub release with the changelog notes.
