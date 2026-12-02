# Fork compatibility guard scope

The compatibility guards compare the working tree directly with the immutable
`upstream/7.24` baseline. Generated reports are evidence only and are never an
input to a compatibility decision.

## Database resources

The governed inventory contains:

- every tracked `*.sql` file outside documentation and example trees;
- resource files below database, schema, migration, and Liquibase paths;
- every tracked non-documentation resource with an actual text identifier in
  the semantic form `ACT_[A-Z0-9_]+`, including MyBatis mappings and Webapp
  queries.

The inventory comparison detects additions, modifications, deletions, and
renames. The supported database scope permits removal of dialect-specific Db2, SQL Server,
MySQL/MariaDB and Oracle SQL files, mapper statements and Liquibase dialect
properties. The guard compares all retained PostgreSQL/H2 SQL files with the
baseline and verifies the retained mapper and changelog definitions. Java
source containing query fragments is excluded because Java
source compatibility is governed separately. Documentation and example-only
resources are excluded because they are not loaded by the supported runtime.
Frontend localization JSON is excluded even when prose mentions an `ACT_*`
identifier; it is not schema or database configuration.

The independently recomputed baseline contains 607 governed resources: 546
SQL files, 57 XML/MyBatis resources with `ACT_*` identifiers, three non-SQL
Liquibase resources, and one other database resource. The deterministic
aggregate evidence is written to
`build/reports/database-compatibility-scope.txt` without absolute paths.

The guard compares the two relocated starter SQL fixtures with their original
paths in the baseline. The former starter's dedicated Liquibase test
configuration is retired with that test suite.

The permanent negative controls include both
`spring-boot-4-starter/starter/src/test/resources/db/sql/insert-history-data.sql`,
which was outside the earlier two-path implementation, and an `ACT_HI_ATTACHMENT`
mutation in the real `Attachment.xml` MyBatis mapping.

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
