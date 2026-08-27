# Release evidence index

Reviewed on 2026-08-27. This package separates verified publication provenance,
configured CI gates, retained pre-release reports and missing deployment
acceptance evidence. It does not itself create or close a GitLab Release.

## Source

| Item | Value / source |
| --- | --- |
| Fork tag | `7.24.0-unibpm.1` |
| Fork source SHA | `92dc17a3bf58e04820ee26de1289aaf4130e8b12` |
| Upstream baseline SHA | `2d8b7ed86ba912991613a99eea25ce7c486604d9` |
| Baseline refs | `upstream/7.24`, `7.24.0^{commit}`, `camunda-7.24.0-upstream^{commit}` |
| Exact baseline record | [BASELINE.md](BASELINE.md) |

Local refs and read-only remote tag/main lookup agree. The release tag is not
moved to the later documentation commit. The release source, not `main` HEAD,
identifies the sources that produced the Maven artifacts.

## Maven

| Item | Value |
| --- | --- |
| Registry | [Project 14 Maven Registry](https://scm.reunico.com/api/v4/projects/14/packages/maven) |
| Version | `7.24.0-unibpm.1` |
| Coordinate count | 37 = 24 runtime + 13 supporting POM |
| Publication pipeline | [4350](https://scm.reunico.com/reunico/unibpm-engine/-/pipelines/4350) |
| Manifest SHA-256 | `0f986bfbc3c84080d02c80d25be0fa11dccf04b2e51e1186ee81712841aa1ce9` |
| Receipt publication time | `2026-08-14T12:20:46Z` |

Both locally available publication receipts were inspected and matched against
Git and the exact manifest bytes. Their hashes are recorded in
[BASELINE.md](BASELINE.md); the original files are expected from
`release:maven-publish` in pipeline 4350. They are not duplicated in this commit.

The checked-in manifest intentionally remains scope evidence with
`publicationExecuted: false`. The separate receipt is the publication record.
No artifact, manifest or receipt is regenerated to imply a new publication.

## CI

| Pipeline | Evidence status |
| --- | --- |
| [Maven publication 4350](https://scm.reunico.com/reunico/unibpm-engine/-/pipelines/4350) | ID, URL, source and completed 37-coordinate publication are recorded in both receipts. Individual job results/logs were not independently retrieved in this audit. |
| Tag pipeline for `7.24.0-unibpm.1` | `NOT_RECORDED`; ID/URL/result: `NEEDS_OWNER_INPUT`. Anonymous project API returned HTTP 404; this does not prove that the pipeline is absent. |

The [CI definition](../../../.gitlab/ci/fork-release.yml) is unchanged between
the release source and the reviewed documentation base. It requires toolchain,
release-tooling tests, Checkstyle, compatibility guards, negative controls,
Maven verify, fresh consumer, PostgreSQL 16, SBOM/license checks, dependency
scan and Docker-scope checks before publication. `release:maven-policy` is
also a mandatory publication dependency. This describes enforced configuration,
not a newly downloaded job-by-job PASS report.

### Tag pipeline Maven safety

`TAG_MAVEN_WRITE: IMPOSSIBLE` under the checked-in CI definition and publisher.

The sole allowing rule for `release:maven-publish` requires all of:

```text
CI_COMMIT_BRANCH == "development"
CI_COMMIT_TAG == null
CI_COMMIT_REF_PROTECTED == "true"
when: manual
```

The fallback is `when: never`. A pipeline for tag `7.24.0-unibpm.1` has a
non-empty tag and cannot satisfy that rule, even if the tag is protected.
`release:maven-policy` has the same ref restriction. The
[publisher](../../../scripts/publish-allowlisted-artifacts.sh) independently
rejects any non-development branch, non-empty tag or unprotected ref before
network access. Tag verification jobs do not publish Maven packages to GitLab;
fresh-consumer `deploy-file` operations target a temporary local `file:`
repository only.

This is a static safety conclusion for the reviewed source, not proof that a
tag pipeline ran, nor an assertion about future CI edits or administrative
changes. No publication command or live policy-changing operation was run.

## Expected GitLab Release artifacts

Generated paths below are relative to `build/reports/` unless stated otherwise.
Pipeline 4350 is the publication-associated source to preserve. Actual artifact
availability and job IDs need confirmation in GitLab; a path in CI is not proof
that an artifact is still downloadable. A later tag run must be labelled with
its own pipeline ID and must not replace the original publication receipt.

| Name | Expected source job / pipeline | Purpose |
| --- | --- | --- |
| [RELEASE-NOTES.ru.md](RELEASE-NOTES.ru.md) | This docs change after review/merge | Russian GitLab Release description and supported-scope summary. |
| [BASELINE.md](BASELINE.md) | This docs change after review/merge | Immutable source/tag, toolchain and publication identity. |
| [DEV-STAGE-SMOKE.md](DEV-STAGE-SMOKE.md) and owner smoke attachments | This docs change plus `reunico/unibpm` build/deployment and QA evidence; pipeline IDs `NEEDS_OWNER_INPUT` | Local/dev/stage results, actual consumer SHA, images and digests. Incomplete until owner inputs are attached. |
| `unibpm-release-sbom.cdx.json` and `.json.sha256` | `fork:sbom`, pipeline 4350 | CycloneDX 1.6 publication dependency-exposure SBOM and checksum; not the deployed-image SBOM. |
| `publication-manifest.json` and `publication-manifest.txt` | `release:maven-publish`, pipeline 4350; generated/checked by release tooling | Exact 37-coordinate publication list; JSON must match the recorded manifest SHA-256. Existing [JSON](../../../build/reports/publication-manifest.json) and [text](../../../build/reports/publication-manifest.txt) are also tracked scope evidence. |
| `maven-publication-receipt.json` | `release:maven-publish`, pipeline 4350 | Machine-readable version/source/pipeline/registry/count/time/manifest binding after remote verification. |
| `maven-publication-receipt.txt` | `release:maven-publish`, pipeline 4350 | Human-readable publication receipt with the same fields. |
| `publication-checksums.sha256`, `publication-progress.tsv` | `release:maven-publish`, pipeline 4350 | Per-file checksums and publication/readback or safe-resume events. |
| CI results: job URLs/logs and `**/target/{surefire,failsafe}-reports/*.xml` | `fork:maven-verify`, `fork:postgresql16` and other verification jobs, pipeline 4350; tag pipeline separately when identified | Source-bound gate results, test counts, failures and skips. |
| `verification-reactor.txt` | `fork:maven-verify` and `release:maven-publish`, pipeline 4350 | Verification command, expanded reactor and aggregate test result. The [tracked pre-release report](../../../build/reports/verification-reactor.txt) is dated 2026-08-11, not evidence of a new tag run. |
| `postgresql16.txt` | `fork:postgresql16`, pipeline 4350 | Actual ephemeral CI server version and successful engine persistence-test result; not dev/stage database proof. |
| `publication-consumer-smoke.txt` | `fork:fresh-consumer`, `fork:sbom`, `release:maven-publish`, pipeline 4350 | Isolated 37-coordinate resolution and synthetic-consumer test result; [tracked report](../../../build/reports/publication-consumer-smoke.txt) is available. |
| `license-compliance.txt` | `fork:sbom`, pipeline 4350 | License metadata completeness and exact approved-license-label policy result. |
| `fork-dependency-scan-osv.json`, `fork-dependency-scan-summary.txt` | `fork:dependency-scan`, pipeline 4350 | OSV findings, severity summary, scanner version and scan scope/time; CI artifacts not available locally in this audit. Preserve them, including any findings. |
| `gitlab-maven-policy.txt` | `release:maven-policy`, pipeline 4350 | Evidence of targeted server-side immutability at publication time; current live policy was not rechecked. |
| `checkstyle.txt`, compatibility reports, negative-control job log | `fork:checkstyle`, `fork:compatibility`, `fork:negative-controls`, pipeline 4350 | Style, source compatibility and fail-closed guard evidence. |
| `docker-scope.txt` | `fork:docker-scope`, pipeline 4350 | Confirms that this fork publishes Maven artifacts, not a runtime image. |

### Artifact retention and interpretation

- Preserve release notes, SBOM/checksum, manifests, baseline, CI results,
  dev/stage smoke and license report as required release evidence, plus both
  publication receipts. Retain scan findings and publication/policy reports.
- CI expiry is not permanent Release retention: currently Maven verification
  artifacts expire in 7 days, several verification reports in 14 days,
  SBOM/license in 30 days, dependency scan/policy in 90 days and publication
  artifacts in 1 year. Confirm availability and preserve originals promptly.
  If expired, record the gap; do not rerun publication to recreate evidence.
- Link or attach retained artifacts to the GitLab Release using stable,
  access-controlled locations. Record actual job IDs/URLs when available.
  Do not invent job URLs or imply that attachments have already been uploaded.
- Do not commit generated SBOM, licenses, scan JSON, policy reports or duplicate
  manifests solely for documentation. Do not attach tokens, credential-bearing
  settings, private keys, environment dumps or unsanitized application logs.
- `REPORT_ONLY_FOR_FINDINGS` is not a clean-security result. Third-party security
  remediation and real consumer-image validation remain separately controlled.

## Closure checklist

Publication provenance and static tag safety are verified. Before formal
Release closure, fill the consumer/image/smoke gaps in
[DEV-STAGE-SMOKE.md](DEV-STAGE-SMOKE.md), identify the actual tag pipeline and
its result, confirm retained CI artifact availability, and attach the required
evidence. None of these steps requires moving the existing release tag or
republishing `7.24.0-unibpm.1`.
