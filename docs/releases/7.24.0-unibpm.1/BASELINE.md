# Release baseline

Verified on 2026-08-27 against Git refs, the allowlist/BOM/manifest, CI scripts,
and the available JSON/TXT publication receipts. Values below identify the
published Maven release, not the later documentation commit.

```yaml
release: "7.24.0-unibpm.1"
repository: "reunico/unibpm-engine"
git_tag: "7.24.0-unibpm.1"
git_tag_object: "1b5fed6790087f45da6942916fab1ac573580b3f"
fork_release_source: "92dc17a3bf58e04820ee26de1289aaf4130e8b12"
maven_publication_pipeline: 4350
maven_publication_pipeline_url: "https://scm.reunico.com/reunico/unibpm-engine/-/pipelines/4350"
publication_time_utc: "2026-08-14T12:20:46Z"
runtime_artifacts: 24
supporting_poms: 13
published_coordinates: 37
publication_manifest_sha256: "0f986bfbc3c84080d02c80d25be0fa11dccf04b2e51e1186ee81712841aa1ce9"
maven_registry: "https://scm.reunico.com/api/v4/projects/14/packages/maven"
upstream_version: "7.24.0"
upstream_edition: "Community Edition"
upstream_baseline_sha: "2d8b7ed86ba912991613a99eea25ce7c486604d9"
baseline_refs:
  "upstream/7.24": "2d8b7ed86ba912991613a99eea25ce7c486604d9"
  "7.24.0^{commit}": "2d8b7ed86ba912991613a99eea25ce7c486604d9"
  "camunda-7.24.0-upstream^{commit}": "2d8b7ed86ba912991613a99eea25ce7c486604d9"
java: "17"
maven_wrapper: "3.8.8"
database_target: "PostgreSQL 16"
documentation_branch: "docs/8037-release-evidence"
documentation_base_origin_main: "71eeea9d2d2e95386fb5b4710a7e8eab26677603"
tag_pipeline_id: "NEEDS_OWNER_INPUT"
tag_maven_write: "IMPOSSIBLE"
```

## Verification / provenance

- `git rev-parse '7.24.0-unibpm.1^{commit}'` equals `fork_release_source`.
  Read-only `git ls-remote origin` also confirmed the tag object, peeled commit
  and `main` SHA above. The existing documentation branch started at that
  `origin/main`, not at the release tag.
- The three baseline refs above resolve to the same accepted upstream commit.
- [Allowlist](../../../ci/maven-publication-allowlist.txt),
  [BOM](../../../bom/camunda-bom/pom.xml) and
  [manifest](../../../build/reports/publication-manifest.json) agree:
  24 runtime JAR coordinates, 13 supporting POM coordinates, 37 total.
  The `classes` classifier is part of the Jakarta Webapp coordinate identity.
- SHA-256 applies to the exact bytes of `publication-manifest.json`, not to
  its text rendering. The manifest and examined CI/publication inputs are
  unchanged between the release source and the documentation base.
- The manifest's `publicationExecuted: false` describes generated scope
  evidence. Actual publication is recorded separately by the receipts; that
  field is not edited to manufacture publication evidence.
- Java/Maven requirements come from the
  [toolchain check](../../../scripts/verify-build-toolchain.sh) and
  [Wrapper properties](../../../.mvn/wrapper/maven-wrapper.properties).
  PostgreSQL 16 comes from the
  [CI service and jobs](../../../.gitlab/ci/fork-release.yml); this is not proof
  of the database version or schema in dev/stage.

The inspected local copies of the pipeline receipts are not duplicated in Git:

| Receipt | SHA-256 of inspected copy |
| --- | --- |
| `maven-publication-receipt.json` | `9494bd3868175a8cff41d97c04bdf330cdc1f1df9544cb4f9bb3ab97bdd01c29` |
| `maven-publication-receipt.txt` | `e8d61579a34d8c057d841d579c147e81dc6fd1ab5328cfcc24f98abd0207eb03` |

They agree on version, source/ref, pipeline, registry, time, coordinate count
and manifest hash. Preserve the originals from `release:maven-publish` in
pipeline 4350 as GitLab Release evidence. This audit did not independently
retrieve authenticated CI job results or re-verify live registry policy.

See [RELEASE-EVIDENCE.md](RELEASE-EVIDENCE.md) for artifact sources and tag
pipeline safety, and [DEV-STAGE-SMOKE.md](DEV-STAGE-SMOKE.md) for deployment
acceptance gaps.
