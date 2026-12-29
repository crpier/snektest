# Releasing Snektest

Choose **rehearse** or **publish** before starting. An instruction to prepare,
check or dry-run a release is not permission to publish. The helper is local
only. Branches, pull requests, merges, tags, GitHub releases and PyPI uploads
are separate operator actions. Never change Actions settings to make a cut.

## Rehearse a stable release

Run from the root of a trusted checkout. Use GIL-enabled CPython 3.15 and the
repository's pinned uv. Review `git status --short --untracked-files=all` first:
the rehearsal includes working changes and non-ignored untracked source.
Keep unrelated local files and secrets out of the input. Choose an unused
stable `X.Y.Z` matching the three checked-in `X.Y.Z.devN` pins. The commands
below derive a candidate from the checkout; confirm it is unused before
proceeding. The output must not exist. Its parent directory must already
exist outside the checkout.

```sh
export UV_CACHE_DIR="$(uv cache dir)"
version=$(uv run --locked python -c 'import snektest; print(snektest.__version__.partition(".dev")[0])')
lab=$(mktemp -d)
uv run --locked python scripts/release.py --dry-run "$version" --out "$lab/rehearsal"
(cd "$lab/rehearsal" && sha256sum --check SHA256SUMS)
```

This prepares the version, test expectations and changelog in a **copy**.
It checks the lock and can refresh it in the copy only. It skips ignored
untracked files, links and common private paths, but does not scan file contents.
It runs the complete [release gate](../scripts/release_check.py), builds a wheel
and source archive, and checks each installation. Expect dependency downloads
and advisory queries, not a fully offline run. Inspect the release notes,
filenames, versions and SHA-256 digests. Do not upload rehearsal artifacts,
even if the source looked clean. A successful rehearsal proves neither remote
permissions nor availability of a version. No upload credential is needed.

## Before a real cut

1. Confirm explicit authorization to release **Snektest** and resolve the target
   version. For a requested patch, inspect the latest stable version on GitHub
   and PyPI, the development identity and breaking changes. Stop on disagreement
   or ambiguity. Don't infer a major release from a breaking change.
2. Verify `origin` is `crpier/snektest`. Check local and remote tags, GitHub
   releases (including drafts), PyPI project JSON and the changelog. Require a
   new, increasing version. Treat network/authentication errors as unknown, not
   as proof of absence. Never reuse a deleted or partially published version.
3. Check `gh api repos/crpier/snektest/actions/permissions --jq .enabled`.
   **Disabled:** follow the manual path below. The local gate covers the host
   OS; it is not the hosted Linux/macOS/Windows matrix. Manual uploads do not
   provide the tag workflow's attestations. **Enabled or unknown:** stop and
   resolve the publication route *before pushing a tag*. The
   [tag workflow](../.github/workflows/release.yml) can publish automatically.
   Never race it with a manual upload.
4. Check GitHub access and the availability of the unlocked local publishing
   credential without displaying its contents. Keep credentials out of builds
   and tests. If the credential isn't available, stop before tagging. Do not
   ask for tokens in chat or assume a previous one-use handoff is persistent.

These read-only checks work for rehearsals too. Inspect all matching tags and
releases, not only the latest line. `git ls-remote --exit-code` returns 2 for
no matching ref; a failed connection is not the same result.

```sh
git remote get-url origin
git status --short --branch
git tag --list 'v*' --sort=-version:refname
git ls-remote --tags origin 'refs/tags/v*'
gh release list --repo crpier/snektest --limit 100
gh api repos/crpier/snektest/actions/permissions --jq .enabled
curl -q -fsS https://pypi.org/pypi/snektest/json | jq '.info.version, (.releases | keys)'
```

## Prepare and verify the source

- Start from the intended reviewed changes on up-to-date `main`. Separate any
  unrelated or uncommitted changes first. Use a release branch and PR.
- Set `__version__` in `snektest/_version.py` and `_VERSION` in both
  `tests/isolated/test_public_api.py` and `tests/meta/test_distribution_artifacts.py`.
  Review the user-visible changes since the last tag. Rename `## Unreleased`
  to `## X.Y.Z` in `CHANGELOG.md` and check its contents. Run `uv lock --check`;
  update and review the lockfile only if needed. The editable project entry may
  have no version field.
- Run `uv run --locked python scripts/release_check.py` before opening the PR.
  Review failures, both test passes and their slowest selectors, coverage,
  dependency audit and artifact tests. Never shorten the gate or change the CI
  budget. Record the approved commit and tree IDs. Merge through the PR.
- Fetch `origin/main`. Verify the actual merge commit is on `origin/main`,
  matches the PR's `mergeCommit` and has the approved tree. Check the linked PR
  is merged into `main` (`gh api repos/crpier/snektest/commits/COMMIT/pulls`).
  Stop on drift; review and gate the intended source again. Use a clean checkout
  of that exact merge commit for the release build.

## Build and publish manually (Actions disabled only)

1. From the clean merged revision, set `version` to the chosen bare number and
   `lab` to a new private directory outside the checkout. Run
   `uv run --locked python scripts/release.py --build "$version" --out "$lab/verified"`.
   This requires stable pins, reads committed blobs from `HEAD`, reruns the gate
   and verifies the archives. Compare the printed commit to the verified PR
   merge. Run `(cd "$lab/verified" && sha256sum --check SHA256SUMS)` and review
   `release-notes.md`. Record the Git commit, tree and hashes; retain all four
   files until remote verification succeeds. Never reuse `dist/` or publish a glob.
2. Recheck the version is unused, Actions is still disabled and the credential
   is available. Create an annotated tag `vX.Y.Z` at the verified merge commit.
   Verify the peeled commit and push **only that tag**. Verify the remote tag
   resolves to the same commit. Never move or delete a release tag.
3. Create a GitHub **draft** with `gh release create` using `--verify-tag`,
   `--draft`, the reviewed notes file and the two exact artifacts plus
   `SHA256SUMS`. Verify the draft's downloaded assets against the local hashes.
   This prevents announcing a release that isn't yet installable.
4. Recheck the local digests. Supply the PyPI credential only to the upload
   process as `UV_PUBLISH_TOKEN` from the local keyring, with tracing off and
   ambient publishing overrides cleared. Use `uv --no-config publish` with
   `--trusted-publishing never --publish-url https://upload.pypi.org/legacy/`
   and the two exact verified paths. Never pass a token in argv, print it, or put it in a
   repository file, task description, logs, shell history or global environment.
5. Fetch `https://pypi.org/pypi/snektest/X.Y.Z/json`. Require the expected
   version and exactly the two filenames, each with the matching SHA-256 and
   not yanked. From outside the checkout, install the exact version from public
   PyPI in a new environment without a cached local build. Check the imported
   version, `snektest --version` and a bundled example. Then publish the draft,
   verify the public release and report links, version, commit and digests.
6. In a separate follow-up PR, restore `## Unreleased` above the release notes
   and advance the same three version pins to a fresh development identity
   for the next release. Check the lock and run the gate.
   Do not modify the tagged commit.

## Local publishing credential

The manual Linux path uses a project-scoped [PyPI token](https://pypi.org/manage/account/token/)
for `snektest` in the user's Secret Service keyring. The owner can provision
this once in a **private interactive terminal** with `secret-tool store
--label='PyPI: snektest' service pypi.org project snektest account __token__`.
Enter the value only at the hidden prompt. Keep keyring access confined to the
trusted release operator. This is separate from GitHub authentication and
requires a persistent, unlocked keyring. A one-use T3 Code reference is not a
keyring entry. Replace revoked credentials locally; never fall back to a
plaintext credential file.

## Verify from a clean consumer

These read-only remote checks can be rehearsed against the last stable version.
Set `version` to the bare release number. Run outside the repository in a clean
shell with no alternate index, proxy, Python path or credential overrides. Use
an empty directory. Compare both downloaded files with the **original build's**
`SHA256SUMS`, not just the copy downloaded from GitHub. Verify that the PyPI
response names exactly those files and digests before installing.

```sh
gh release download "v$version" --repo crpier/snektest --pattern SHA256SUMS \
  --pattern '*.whl' --pattern '*.tar.gz'
sha256sum --check SHA256SUMS
curl -q -fsS "https://pypi.org/pypi/snektest/$version/json" | \
  jq '.info.version, [.urls[] | {filename, yanked, sha256: .digests.sha256}]'
uv --no-config venv --python 3.15 smoke
uv --no-config --no-cache pip install --python "$PWD/smoke/bin/python" \
  --default-index https://pypi.org/simple "snektest==$version"
smoke/bin/python -I -c 'import snektest; print(snektest.__version__)'
smoke/bin/snektest --version
smoke/bin/snektest --example basic > test_basic.py
smoke/bin/snektest --no-cache test_basic.py
```

## If anything stops

Before the tag, fix the problem and repeat validation. After the tag, retain
all verified bytes and record the last confirmed step. Inspect remote state
before retrying, including after a timeout. If one file is missing, verify the
existing remote digest and confirm recovery authorization before uploading only
the missing original file. If both are present, verify them rather than retrying.
If the release exists but a digest differs, stop and notify the maintainer;
don't overwrite, delete, yank, retag or rebuild under the same identity. A failed
announcement or next-development PR is not grounds to republish.
