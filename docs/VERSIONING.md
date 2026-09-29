# Fork versioning

Starting with version 7.25.0, UniBPM Engine continues the Camunda 7 minor release
lineage independently. Version 7.25.0 and subsequent releases are UniBPM Engine
releases and do not correspond to upstream Camunda Platform versions. The
compatibility baseline remains Camunda Platform 7.24.0.

The source version is defined in the root POM. The scripts keep reactor versions
and internal references aligned without rewriting upstream tags or history.

Run `scripts/set-fork-version.sh` from a clean baseline checkout. The script uses the Maven Versions Plugin with `processAllModules=true`, disables backup POMs, then runs structural verification and writes `build/reports/version-change-report.txt`. It is idempotent at the target version.

The controlled change covers reactor project versions, internal parents, and explicit internal reactor dependency/plugin references. It intentionally preserves:

- upstream SCM `<tag>7.24.0</tag>` metadata;
- descriptive text identifying the last Camunda community release;
- historical engine coordinates in database-migration fixtures;
- third-party dependency and plugin versions in the existing modules.
  The separate Boot 4 line follows `ci/spring-boot-4-dependencies.json` and
  [its architecture decision](ADR-SPRING-BOOT-4.md).

`scripts/verify-fork-version.sh` rejects missing modules, partial reactor version changes, unknown old internal references, and Versions Plugin backup files. `scripts/verify-third-party-versions.sh` compares version properties and explicitly versioned external dependency/plugin coordinates with `upstream/7.24`.
