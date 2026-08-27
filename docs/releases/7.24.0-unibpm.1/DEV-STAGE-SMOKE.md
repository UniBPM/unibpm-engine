# UniBPM Engine 7.24.0-unibpm.1 — Dev / Stage Smoke

Evidence review date: 2026-08-27. This records available evidence, not a new
deployment or test run. The owner reports that local, dev and stage validation
was performed; a complete, source/image-bound acceptance record was not found
in the reviewed material. Missing records do not mean a check was never run.

Status meanings:

- `PASS`: the stated scope has supporting evidence.
- `NOT_TESTED`: explicitly outside the performed test scope.
- `NOT_RECORDED`: a reproducible result or its deployment attribution is missing.

## Fork release

| Field | Value |
| --- | --- |
| Version | `7.24.0-unibpm.1` |
| Fork source SHA | `92dc17a3bf58e04820ee26de1289aaf4130e8b12` |
| Maven pipeline | [4350](https://scm.reunico.com/reunico/unibpm-engine/-/pipelines/4350) |
| Maven coordinate count | 37: 24 runtime + 13 supporting POM |

Publication provenance: [BASELINE.md](BASELINE.md).

## Consumer

| Field | Value |
| --- | --- |
| UniBPM repository | `reunico/unibpm` |
| Consumer commit used for accepted dev/stage deployment | `NEEDS_OWNER_INPUT` |
| Image | `NEEDS_OWNER_INPUT` |
| Image digest | `NEEDS_OWNER_INPUT` |
| Inspected migration ref | `feature/8037-test-fork` |
| Inspected migration commit | `e284a19aee4d4fd0cb4852f59dc2ff2cc3eb33a7` |

Local and remote-tracking migration refs resolve to the inspected commit.
Its [root POM](https://scm.reunico.com/reunico/unibpm/-/blob/e284a19aee4d4fd0cb4852f59dc2ff2cc3eb33a7/pom.xml)
sets `camunda.version=7.24.0-unibpm.1` and the project-14 Maven repository.
This proves source configuration only: neither the branch name nor its commit
proves which image was built, deployed or tested. The consumer checkout now
being on another working branch is not deployment evidence either.

## Local

| Check | Status | Evidence / limitation |
| --- | --- | --- |
| Anonymous Maven resolution from GitLab | NOT_RECORDED | Reported as performed; no retained real-consumer resolution report with repository access mode was found. Publication receipts do not prove anonymous read. |
| Fork dependency resolution — isolated synthetic consumer | PASS | [Committed report](../../../build/reports/publication-consumer-smoke.txt): fresh cache, 37 staged coordinates, successful `dependency:tree`, `dependency:go-offline` and tests; REST, Spring 6, Webjar, Jakarta classes and Spin JSON resolved. This is a local staging repository, not live GitLab. |
| Fork dependency resolution — actual UniBPM application | NOT_RECORDED | Migration POM config is verified, but the corresponding dependency-tree/build output is not retained here. |
| UniBPM Engine build | NOT_RECORDED | Owner reports a local build; an attributable build result is required. The fork reactor report is not a consumer build report. |
| Jib local build | NOT_RECORDED | Owner reports a local Jib build; image identifier, digest and build output are required. |
| Application startup / local smoke | NOT_RECORDED | Owner reports application smoke; timestamped startup and scenario results tied to that image are required. |

The [fork verification reactor report](../../../build/reports/verification-reactor.txt)
records SUCCESS on 2026-08-11, 50 projects and 21 603 tests. It is pre-release
fork evidence, not a fresh consumer or deployed-image acceptance run.

## Dev

| Deployment field | Value |
| --- | --- |
| Environment / namespace | `NEEDS_OWNER_INPUT` |
| Consumer SHA / build pipeline | `NEEDS_OWNER_INPUT` |
| Dev image | `NEEDS_OWNER_INPUT` |
| Dev image digest | `NEEDS_OWNER_INPUT` |
| Validation date / QA owner / report | `NEEDS_OWNER_INPUT` |

All rows below lack a retained dev-specific result bound to source and image.

| Check | Status |
| --- | --- |
| Application startup | NOT_RECORDED |
| Process Engine startup | NOT_RECORDED |
| REST API | NOT_RECORDED |
| BPMN deployment | NOT_RECORDED |
| Process start | NOT_RECORDED |
| User task creation/completion through UniBPM | NOT_RECORDED |
| Cockpit | NOT_RECORDED |
| Admin | NOT_RECORDED |
| Spin/JSON | NOT_RECORDED |
| External Tasks — server-side API / actual consumer | NOT_RECORDED |
| PostgreSQL 16 — actual server version | NOT_RECORDED |
| Absence of `ACT_*` schema/persistence errors during smoke | NOT_RECORDED |

## Stage

| Deployment field | Value |
| --- | --- |
| Environment / namespace | `NEEDS_OWNER_INPUT` |
| Consumer SHA / build pipeline | `NEEDS_OWNER_INPUT` |
| Stage image | `NEEDS_OWNER_INPUT` |
| Stage image digest | `NEEDS_OWNER_INPUT` |
| Validation date / QA owner / report | `NEEDS_OWNER_INPUT` |
| Same Maven fork release as dev | NOT_PROVEN |
| Same immutable image digest as dev | NOT_PROVEN |

The owner reported stage deployment and supplied diagnostics for failing
business-process actions. Those troubleshooting observations do not establish
a successful end-to-end acceptance run or a common immutable dev/stage image.
No blanket `PASS` is inferred from them; final retest results are required.

| Check | Status |
| --- | --- |
| Application startup | NOT_RECORDED |
| Process Engine startup | NOT_RECORDED |
| REST API | NOT_RECORDED |
| BPMN deployment | NOT_RECORDED |
| Process start | NOT_RECORDED |
| User task creation/completion through UniBPM | NOT_RECORDED |
| Cockpit | NOT_RECORDED |
| Admin | NOT_RECORDED |
| Spin/JSON | NOT_RECORDED |
| External Tasks — server-side API / actual consumer | NOT_RECORDED |
| PostgreSQL 16 — actual server version | NOT_RECORDED |
| Absence of `ACT_*` schema/persistence errors during smoke | NOT_RECORDED |

Tasklist is intentionally disabled in the consumer according to the owner.
Its functional UI checks are `NOT_TESTED` / out of scope; do not enable it for
this acceptance. Confirm the expected disabled state separately. User tasks
still need validation through UniBPM; bundled Tasklist resources in the fork
Webapp do not imply that its UI is enabled.

## Overall result

`NOT_RECORDED` — insufficient evidence for formal dev/stage acceptance `PASS`.
The Maven release is published and its provenance is verified; deployment
acceptance remains an evidence-completion item, not a reason to republish it.

Before formal GitLab Release closure, the owner must supply:

1. Exact consumer SHA and build/deployment pipeline for each environment.
2. Full image reference and immutable digest actually observed in dev and stage;
   prove equality, or record the discrepancy instead of asserting promotion.
3. Dated, environment-specific smoke results with QA owner and sanitized logs
   covering each checklist row, including retests of reported failing actions.
4. Retained local resolution/build/Jib/startup results if those local checks
   are to be claimed as PASS.

No Kubernetes query or mutation, image build, Maven build or runtime test was
performed for this documentation task. Authenticated access to an unambiguous
stage target was not established, so no context/namespace or digest was guessed.
