# Dependency and font inventory

The Python 3.13 x86-64 locks in `backend/` pin versions and wheel hashes resolved from the official PyPI index. The Windows lock was installed into a project-local virtual environment and used by the tests. The Linux lock was resolved for compatible manylinux wheels. Building the Linux container remains open.

[Dependency metadata](../artifacts/dependencies.json) lists package-declared license expressions and classifiers from the resolver. This inventory leaves uncertain metadata visible for manual review. Dependency vulnerability auditing and approved container image digests are release work.

The site serves the Arabic-script subset of Vazirmatn from the cached `@fontsource-variable/vazirmatn@5.3.1` package. Its SIL Open Font License is included beside the font. [License text](../backend/app/assets/OFL-Vazirmatn.txt)
