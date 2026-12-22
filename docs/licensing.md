# Licensing scope

The root [`LICENSE`](../LICENSE) applies to original project-authored application source, tests, and documentation authored for this software, subject to third-party material identified in [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md). It does not relicense third-party dependencies, their bundled components, or any separately owned material.

The notice inventory records locked runtime and development dependencies, their versions, license texts and bundled notices. Hatchling and its current build-time dependency closure are listed separately because build-system requirements are not represented by `uv.lock` and may change when resolved. That closure includes `pathspec` under MPL-2.0; retain its notice and follow file-level obligations if modifying covered files. Re-resolve and review the closure whenever build requirements change.

The MIT license for project code does not cover these data and runtime paths:

- `data/source/handbook.pdf`
- `data/database/deccan_hr.sqlite`
- `data/vectorstore/` (including persistent ChromaDB collections)
- `data/observability/` (including trace databases)

These assets have separate ownership, publication, and access conditions. This repository license must not be used as evidence that they may be redistributed. Local databases, vector stores, and traces should remain excluded from source and container build contexts; the API may mount application data at runtime as configured in Compose.

The lock includes conditional package records for multiple platforms. License notices were collected from the selected locked distribution artifacts, with authoritative upstream texts used when a wheel omitted a license file. The notice file is included in the source distribution, force-included in the project wheel, and copied into `/app` by the shared Dockerfile. The image also needs to retain package license files installed under its virtual environment.
