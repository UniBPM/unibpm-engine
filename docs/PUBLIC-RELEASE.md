# Public UniBPM Engine release

## Public names

| Component | Public name |
| --- | --- |
| Product | UniBPM Engine |
| Developer | REUNICO |
| Distribution and license | Open Source, Apache License 2.0 |
| Version lineage | [UniBPM Engine 7.25 and later](VERSIONING.md) |
| Source repository name | `unibpm-engine` |
| Maven Central namespace | `com.unibpm` |
| Maven group root | `com.unibpm.engine` |
| Target Maven artifact naming | `unibpm-engine-*` |
| Engine JAR | `unibpm-engine` |
| Spring Boot 4 starter | `unibpm-engine-spring-boot-starter-4` |
| Standalone distribution | UniBPM Engine Run |
| Docker image | `reunico/unibpm-engine` |
| Russian-language site | [unibpm.ru](https://unibpm.ru) |
| English-language site (planned) | [unibpm.com](https://unibpm.com) |
| Community | [forum.reunico.com](https://forum.reunico.com) |

## Public release acceptance

| Area | Evidence for the release candidate |
| --- | --- |
| Naming and provenance | Product and user-facing branding match the public names. Compare the staged POMs with the naming convention and record any agreed exceptions. The source and archives carry `LICENSE`, `NOTICE` and upstream attribution. |
| Supported stack | [Module scope](MODULE-SCOPE.md) matches the release. CI verifies each supported Java release and the packaged Run distribution. PostgreSQL is primary and H2 serves tests and demos. |
| Compatibility | The checks in [Compatibility guards](COMPATIBILITY-GUARDS.md), a fresh Maven consumer, and a PostgreSQL migration of an active Camunda process with history pass for the candidate. |
| Release pipeline | Verify that release jobs reuse files from a single build of the candidate commit. Keep the test results, Sources and Javadoc JARs, signatures, dependency scan, SBOM, license audit and checksums with its SHA. |
| Maven Central | Review the source JARs and generated POMs. Verify unauthenticated access to the published Maven coordinates. |
| GitHub sources | Review the tagged tree and its entire reachable Git history. Verify anonymous access to the approved commit on `main` and the exact release tag before signing the Maven bundle. |
| GitHub Releases | Verify anonymous downloads of the tested Run 4 ZIP and TAR.GZ, SHA256SUMS and release notes. |
| Documentation and community | Publish the Russian documentation linked from the [README](../README.md) and verify the UniBPM Engine forum section. |
| Review and acceptance | Record independent review and acceptance, fixes and unresolved limits in the MR. For the AI First pilot, record the effort, time, available AI costs and iterations. |

## Compatibility with Camunda 7.24.0

Preserve Java package names and public signatures, including `org.camunda.bpm.*`, so existing Java delegates and plugins can continue to use those types. Preserve the BPMN and DMN XML namespaces, the `/engine-rest` API, existing configuration keys such as `camunda.bpm.*` and the `ACT_*` schema. Run the release checks in `scripts/compatibility` against the 7.24.0 baseline.

Deploy BPMN and DMN on Camunda 7.24.0 and start a process. Start the candidate against a copy of this PostgreSQL database with auto-deployment and schema updates disabled. Resume the process through REST and verify the original model bytes, the decision and task history, the original variable and the result of a Java delegate compiled against Camunda 7.24.0. Exercise the Spring Boot 4 starter and keep documented Run bind-address and CORS defaults in the migration guide.

## Maven coordinates

The source reactor and Maven Central use the same Maven group and artifact IDs for the supported runtime libraries. Runtime groups use `com.unibpm.engine` and its subgroups, including `com.unibpm.engine.model` and `com.unibpm.engine.springboot`. The [coordinate map](../ci/public-maven-coordinate-map.txt) covers the entire publication allowlist.

Since 7.25.3, the reactor root, shared parent, BOMs and Spring Boot 4 application parent use UniBPM coordinates. GitLab Maven Registry and Maven Central serve the same POMs and JARs for the shared coordinates. Consumers can use either registry or both for a release version.

The reactor builds `unibpm-engine-webapp-jakarta-classes` with the `classes` classifier. Release staging makes it the primary JAR in both registries. The public Maven bundle includes Spin Jakarta XML and the Connect HTTP and SOAP providers. Run includes both formats and both providers. The FEEL implementation from `org.camunda.feel` is a separately versioned third-party dependency.

| Consumer | Integration |
| --- | --- |
| Embedded engine, or an application managing its own Spring stack | Import `unibpm-engine-bom` and use UniBPM coordinates for direct dependencies. The catalogue manages UniBPM modules only. |
| Spring Boot 4 application with its own parent | Import `unibpm-engine-bom-spring-boot-4` where Boot dependencies are managed. Use `unibpm-engine-spring-boot-starter-4-rest` and `unibpm-engine-spring-boot-starter-4-webapp` for the required endpoints. |
| Application inheriting the standard Spring Boot parent | Inherit `unibpm-engine-spring-boot-4-parent` to retain Boot build defaults and the resolved platform versions. |
| Standalone distribution | Use a Run archive or a container image confirmed for the release. Test existing process deployments, REST clients and configuration on a copy of the database. |

Projects importing `org.camunda.bpm:camunda-bom:7.24.0` switch the BOM and their direct dependency coordinates in the consumer POM. A BOM manages versions for the coordinates it declares. Existing published Camunda and private fork artifacts retain their original coordinates. Update exclusions and managed coordinates as part of the same change. Both versions of the same classes can appear on one classpath because Maven sees different group and artifact IDs. Apply the Maven Enforcer rule and review the resolved dependency tree for each extension. [Consumer setup](INTEGRATION.md#защита-от-конфликтующих-maven-зависимостей).

An application that already manages its platform uses the new catalogue and declares its engine dependency with the same namespace. Define `unibpm.engine.version` with a released UniBPM Engine version once available.

```xml
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>com.unibpm.engine</groupId>
      <artifactId>unibpm-engine-bom</artifactId>
      <version>${unibpm.engine.version}</version>
      <type>pom</type>
      <scope>import</scope>
    </dependency>
  </dependencies>
</dependencyManagement>
<dependencies>
  <dependency>
    <groupId>com.unibpm.engine</groupId>
    <artifactId>unibpm-engine</artifactId>
  </dependency>
</dependencies>
```

## Stage public Maven artifacts locally

Run these commands from a clean checkout to stage a local public Maven repository:

```bash
selectors=":unibpm-engine-bom,:unibpm-engine-bom-spring-boot-4,:unibpm-engine-spring-boot-4-parent"
selectors="$selectors,:unibpm-engine-plugin-connect,:unibpm-engine-connect-soap-http-client"
selectors="$selectors,:unibpm-engine-spin-dataformat-xml-dom-jakarta,:camunda-bpm-run-4,:unibpm-engine-keycloak-spring-7"
./scripts/verify-supported-scope.sh --public-release
mkdir -p target
./mvnw -B -ntp -pl "$selectors" -am -Ppublic-release-docs \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom \
  -Doutput="$PWD/target/public-effective-pom.xml"
python3 scripts/prepare-public-maven-repository.py \
  --effective-pom target/public-effective-pom.xml \
  --output target/public-maven/repository \
  --with-documentation
```

The public build uses the locked open-source Webapp dependencies and checks the security backports before bundling them.

The local Maven repository contains the runtime JARs listed in the [coordinate map](../ci/public-maven-coordinate-map.txt), both BOMs and the Spring Boot 4 application parent. It removes managed entries for excluded fork modules. Runtime POMs use the resolved build model and the published coordinates. The embedded Maven metadata uses the same coordinates as the staged POMs.

The engine brings `unibpm-engine-mybatis` transitively. It retains the MyBatis 3.5.15 SQL mapper and carries updated OGNL and Javassist. Consumers that also declare `org.mybatis:mybatis` need to exclude the extra JAR to keep one implementation on the classpath. [Backport decision and verification](ADR-MYBATIS-BACKPORT.md)

Use the generated path as a `file:` Maven repository for compatibility tests. The output directory must be new. The protected release jobs use the public GitHub project URL and the release tag in generated POMs. Set the same metadata in a local candidate with `--project-url` and `--scm-tag`.

## Release jobs

The GitLab publication job publishes the verified Maven candidate to the project
registry. The protected tag pipeline compares every shared POM and JAR with
that registry before allowing the public release jobs.
The source job moves GitHub `main` to the approved release commit and publishes
its exact tag. After anonymous source verification, the signing job signs
the consumer-verified Maven bundle. The Central publication job verifies
the public files by anonymous HTTPS. The Run job uploads the verified archives,
checksums and notes to GitHub Releases and verifies their downloads.
[Maintainer runbook](GITLAB-CI-RELEASE.md#publish-to-maven-central-from-gitlab).

## Run distribution

The Boot 4 build produces `distro/run-4/distro/target/unibpm-engine-run-boot4-<version>.zip` and the matching TAR.GZ. The packaged launch scripts start `unibpm-engine-run-boot4-core.jar`. The Java matrix verifies the contents and SHA-256 of both archives and exercises the Webapps, REST and the HTTP and SOAP connectors before release.

## Security work before publication

- Verify the MyBatis backport tests and the supported SQL dialects, including PostgreSQL migration. The release SBOM records the embedded libraries using metadata from the packaged JAR.
- Webapp builds apply open backports from `webapps/frontend/scripts/patches`. Match advisory findings against the actual browser bundle and record approved High exceptions in the release policy registry. Verify Cockpit, Tasklist and Admin using the release candidate.

## Release preparation

1. Stage the runtime JARs and consumer POMs under the public Maven coordinates. Verify that published dependency trees resolve the UniBPM artifacts. Verify the Run archives from the same build.
2. Confirm source scope and provenance for every shipped module. Preserve `LICENSE`, `NOTICE`, upstream attribution and third-party notices. Review the source JARs and generated POMs for public disclosure. Verify that the SCM metadata identifies the repository and release tag. Tag the release revision in Reunico GitLab and record the build revision it identifies.
3. Use the same candidate as the GitLab Maven release. Verify that its consumers resolve using public dependencies and an empty local repository. Test the shared BOM without Spring Boot, the Boot 4 BOM and parent, and the actual UniBPM application. Verify any third-party modules requested by pilot consumers before declaring them supported.
4. Build SBOMs from the final dependency graph and Run distribution. Scan Java and bundled JavaScript dependencies. Update affected dependencies and backport supported fixes. Confirm the use and applicability of findings without an upstream patch before describing the release as fixed. Run REST, Webapp, Keycloak, scripting, async execution and PostgreSQL migration smoke tests. Use the container and deployment checks in the maintainer runbook for that delivery.
5. Verify `com.unibpm.engine` or its parent namespace `com.unibpm` in [Sonatype Central Portal](https://central.sonatype.org/register/namespace/) and confirm the [publishing tier](https://central.sonatype.org/publish/maven-central-publishing-limits/#company-or-commercial-publishing). Run the publication jobs on the verified tag and retain their receipts.

Before opening the tagged Git history, review it for secrets, private hosts, release evidence and internal automation. Review workflows and TLS fixtures before enabling public builds. Prepare the public README, contribution instructions and vulnerability reporting route.
