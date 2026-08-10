# Fork compatibility guard scope

The task-8037 guards compare the working tree directly with the immutable
`upstream/7.24` baseline. Generated reports are evidence only and are never an
input to a compatibility decision.

## Database resources

The governed inventory contains:

- every tracked `*.sql` file outside documentation and example trees;
- resource files below database, schema, migration, and Liquibase paths;
- non-Java runtime resources below the engine and Webapp assemblies that
  reference `ACT_*` tables, including MyBatis mappings and Webapp queries.

The inventory comparison detects additions, modifications, deletions, and
renames. Java source containing query fragments is excluded because Java
source compatibility is governed separately. Documentation and example-only
resources are excluded because they are not loaded by the supported runtime.
Frontend localization JSON is excluded even when prose mentions an `ACT_*`
identifier; it is not schema or database configuration.

The permanent negative controls include
`spring-boot-starter/starter/src/test/resources/db/sql/insert-history-data.sql`,
which was outside the earlier two-path implementation.

## REST resources

The REST guard parses all tracked `engine-rest/**/src/main/java` sources. It
builds a deterministic record containing resource class, HTTP method,
class-level path, method path, combined resolved path, and media annotations.
Project-local string constants and concatenations used by `@Path` are resolved
across imports and same-package resource interfaces.

This makes a change to `HistoryRestService.PATH` visible even though the
annotation text remains `@Path(HistoryRestService.PATH)`.

## Git command failures

`git grep` exit codes 0 (matches) and 1 (no matches) are valid. Any larger exit
code is an operational failure and causes the guard to fail closed.

Run all permanent negative controls with:

```bash
./scripts/tests/run-release-negative-controls.sh
```
