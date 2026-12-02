# Keep the MyBatis mapper with patched embedded libraries

## Status

Proposed for release review.

## Context

The engine's Camunda 7.24 compatibility baseline uses the MyBatis 3.5.15
SQL mapper. That JAR embeds OGNL 3.4.2. The OGNL maintainers identify
CVE-2026-113730 and include the upstream fix in OGNL 3.4.13.
[Maintainer advisory](https://github.com/orphan-oss/ognl/security/advisories/GHSA-crwc-vw2r-qr6m)

## Decision

Keep the mapper bytecode and resources from MyBatis 3.5.15. Take both relocated
libraries, OGNL 3.4.16 and Javassist 3.33.0-GA, from the same MyBatis 3.6.0
distribution. It uses the same package layout. Preserve their embedded Maven
metadata so dependency scanning inventories the shipped versions.
[MyBatis 3.6.0 release](https://github.com/mybatis/mybatis-3/releases/tag/mybatis-3.6.0)

Keep the upstream license and notice along with the UniBPM backport attribution.
The public Sources JAR combines the matching mapper and both relocated source
packages. The Javadoc describes the mapper and carries the same attribution.
The Run license book identifies the relocated versions. Javassist is
redistributed under its Apache 2.0 option.

## Verification

- `MyBatisBackportTest` verifies the bytecode digest of the upstream
  `OgnlRuntime` that contains the CVE fix. It also exercises MyBatis dynamic SQL
  conditions and collection binding through OGNL and creates a result proxy
  through the relocated Javassist.
- Compare runtime classes against the 3.5.15 mapper and the two relocated
  packages from the 3.6.0 donor. Check that the generated Sources JAR contains
  the matching Java sources and that the runtime, Sources and Javadoc preserve
  the license and attribution entries.
- Run the engine's H2 query tests, PostgreSQL 16 integration and migration
  checks, and the fresh public Maven consumer from the candidate build.

The bytecode verification confirms the upstream fix in the shipped class.
Applications that evaluate untrusted OGNL still need restrictive member access
as described by the maintainers.

## Maintenance

Review MyBatis, OGNL and Javassist upgrades together. Repeat the provenance,
linkage and mapper tests before updating the donor or the pinned digest. Track
this maintenance separately from the release and revisit the repackaging when
a full MyBatis upgrade passes the compatibility suite.
