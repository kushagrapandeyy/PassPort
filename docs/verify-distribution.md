# Run the benchmark from a distribution

The development fixture contains six Costco inputs. Both the wheel and source archive can replay them with egress disabled. This recipe targets CPython 3.12 on Apple silicon. The lock contains hashes for this platform's wheels and pins both the US holiday calendar and tzdata. Ordinary Python CI has a wider platform matrix.

## Stage the build

Run the following in the checkout while downloads are available. Keep the wheelhouse for repeat runs.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
mkdir -p .context/wheelhouse
python -m pip download --only-binary=:all: --require-hashes -r benchmarks/verify/v1/requirements.lock -d .context/wheelhouse
python -m pip install --no-index --find-links .context/wheelhouse --require-hashes -r benchmarks/verify/v1/requirements.lock
python -m build --no-isolation --outdir .context/distributions
```

## Replay a built archive

Choose a new output directory for each run.

```sh
bash scripts/replay_distribution.sh .context/distributions/*.whl .context/wheelhouse .context/wheel-result
bash scripts/replay_distribution.sh .context/distributions/*.tar.gz .context/wheelhouse .context/sdist-result
cmp .context/{wheel-result,sdist-result}/benchmark/manifest.json
```

Each invocation installs the specified file in a fresh temporary environment, disables system timezone lookup, verifies that the installed module lives in the new environment and tests an actual sandbox network denial. It runs the installed verifier against public fixtures under the macOS network sandbox. The output includes the distribution and dependency-lock hashes, the installation log and the benchmark artifacts. Output directories may contain local environment paths. Review the environment file before sharing it.

A successful *development replay* currently returns **1** from the benchmark. Inspect `benchmark/gates.json` to distinguish expected sample shortfalls from integrity failures. `stable_offline_replay`, `source_tree_unchanged`, `negative_suite_passed` and every zero-error check must pass. Exit **2** indicates an invalid corpus or runner error. Exit **0** with `--check` requires every gate, including the final split. The CI job enforces these distinctions for both archives. A hosted CI run and an outside engineer's timed reproduction remain pending.

## Maintainer release checklist

- Have the independent reviewers and custodian reconcile labels, freeze the unseen split, and record their review and hash commitments before revealing it.
- Verify the package name and owner on each index. Configure Trusted Publishing for this repository's `publish-verified.yml` workflow on both indexes and require maintainer approval on the `testpypi` and `pypi` GitHub environments.
- Align the version in package metadata, CLI output, changelog and proposed tag. Inventory both built archives and check that only public evidence is included.
- Retain the final public, checksummed sidecar at `benchmarks/verify/v1/release` for the release checkout. Obtain explicit approval for the tag and uploads. The staged manual workflow validates the tag and manifest digest, builds once, checks the packages with Twine and requires an offline passing final run on both exact archives before either publishing job.
- At the production environment gate, inspect the TestPyPI upload and attestations. After an approved production upload, install the exact published version in a fresh environment, check the downloaded hash and run the public demo. Attach the distribution hashes, dependency inventory, benchmark card and evidence to the release.
