# Public UniBPM Engine release

## Public names

| Component | Public name |
| --- | --- |
| Product | UniBPM Engine |
| Source repository | [`reunico/unibpm-engine`](https://scm.reunico.com/reunico/unibpm-engine) |
| Maven group root | `com.unibpm.engine` |
| Engine JAR | `unibpm-engine` |
| Spring Boot 4 starter | `unibpm-engine-spring-boot-starter-4` |
| Standalone distribution | UniBPM Engine Run |
| Docker image | `reunico/unibpm-engine` |

## Compatibility with Camunda 7.24.0

Preserve Java package names and public signatures, including `org.camunda.bpm.*`, so existing Java delegates and plugins can continue to use those types. Preserve the BPMN and DMN XML namespaces, the `/engine-rest` API, existing configuration keys such as `camunda.bpm.*` and the `ACT_*` schema. Run the release checks in `scripts/compatibility` against the 7.24.0 baseline.

Test an existing Java delegate compiled against Camunda 7.24.0 and deploy an unchanged BPMN/DMN model. Start the candidate with existing settings and a copy of a 7.24.0 PostgreSQL database. Resume an in-flight process through REST, check its task and variables, and confirm that the application starts without a schema migration. Exercise each supported Spring Boot line with its matching starter and keep documented Run bind-address and CORS defaults in the migration guide.

## Maven coordinates

Public Maven groups replace the `org.camunda.bpm` prefix with `com.unibpm.engine`. For example, the model group becomes `com.unibpm.engine.model` and Spring Boot starters use `com.unibpm.engine.springboot`. Commons and Spin use `com.unibpm.engine.commons` and `com.unibpm.engine.spin`. The [coordinate map](../ci/public-maven-coordinate-map.txt) covers the full Maven publication allowlist, including the supporting POMs. Public dependencies and packaged Maven metadata use the mapped coordinates.

The `classes` attachment of `camunda-webapp-jakarta` becomes the primary JAR of `unibpm-webapp-jakarta-classes`. The WAR remains outside the current supported publication surface. Include the optional Connect chain under UniBPM coordinates if it is part of the public starter contract. The current allowlist does not cover that chain. The FEEL implementation from `org.camunda.feel` is a separately versioned third-party dependency.

| Consumer | Integration |
| --- | --- |
| Embedded engine, or an application managing its own Spring stack | Import `unibpm-bom` and use UniBPM coordinates for direct dependencies. The catalogue manages UniBPM modules only. |
| Spring Boot 4 application with its own parent | Import `unibpm-bom-spring-boot-4` where Boot dependencies are managed. Use `unibpm-engine-spring-boot-starter-4-rest` and `unibpm-engine-spring-boot-starter-4-webapp` for the required endpoints. |
| Application inheriting the standard Spring Boot parent | Inherit `unibpm-spring-boot-4-parent` to retain Boot build defaults and the resolved platform versions. |
| Standalone distribution | Deploy the UniBPM Engine Run archive or `reunico/unibpm-engine` image. Test existing process deployments, REST clients and configuration on a copy of the database. |

Projects importing `org.camunda.bpm:camunda-bom:7.24.0` switch the BOM and their direct dependency coordinates in the consumer POM. A BOM manages versions for the coordinates it declares. Existing published Camunda and private fork artifacts retain their original coordinates. Update exclusions and managed coordinates as part of the same change. Audit plugins and transitive dependencies using `mvn dependency:tree`. Both versions of the same classes can appear on one classpath because Maven sees different group and artifact IDs. Ask pilot consumers for their resolved dependency trees to identify required modules outside the current allowlist.

An application that already manages its platform uses the new catalogue and declares its engine dependency with the same namespace. Define `unibpm.engine.version` with a released UniBPM Engine version once available.

```xml
<dependencyManagement>
  <dependencies>
    <dependency>
      <groupId>com.unibpm.engine</groupId>
      <artifactId>unibpm-bom</artifactId>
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

Run these commands from the repository root to build the public release candidate:

```bash
selectors=":camunda-bom,:camunda-bom-spring-boot-4,:camunda-spring-boot-4-parent"
selectors="$selectors,:camunda-bpm-run-4,:camunda-platform-7-keycloak-spring-7"
mkdir -p target
./mvnw -B -ntp -pl "$selectors" -am -Ppublic-release-docs clean verify \
  org.apache.maven.plugins:maven-source-plugin:3.4.0:jar-no-fork \
  org.apache.maven.plugins:maven-javadoc-plugin:3.11.3:jar \
  -DdetectOfflineLinks=false -Dencoding=UTF-8 -Ddocencoding=UTF-8 -Dcharset=UTF-8
./mvnw -B -ntp -pl "$selectors" -am \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom \
  -Doutput="$PWD/target/public-effective-pom.xml"
python3 scripts/prepare-public-maven-repository.py \
  --effective-pom target/public-effective-pom.xml \
  --output target/public-maven/repository \
  --with-documentation
```

The local Maven repository contains 26 runtime JARs, both BOMs and the Spring Boot 4 application parent. The script selects shared artifacts and Boot 4 artifacts. It removes managed entries for excluded fork modules. Runtime POMs use the resolved build model and the published coordinates. The embedded Maven metadata uses the same coordinates as the staged POMs.

The engine brings `unibpm-mybatis` transitively. It retains the MyBatis 3.5.15 SQL mapper and carries updated OGNL and Javassist. Consumers that also declare `org.mybatis:mybatis` need to exclude the extra JAR to keep one implementation on the classpath.

Use the generated path as a `file:` Maven repository for compatibility tests. The output directory must be new. The generated POMs use the Reunico GitLab project URL and its release tag, which matches the Maven version. For another source repository, pass its HTTPS web URL with `--project-url` and its release tag with `--scm-tag`.

For a signed Central bundle, run the staging command again with a new output directory and `--signing-key <GPG-fingerprint>`. GPG must have access to the release key. The command adds and verifies detached signatures for the POMs and JARs. ZIP the `com/` directory from the root of that signed repository for Central Portal.

## Publish to Maven Central from GitLab

In **Settings → CI/CD → Variables**, add these variables with scope `maven-central`
and enable **Protected**. Disable variable expansion for the token, key and passphrase.
Keep debug tracing disabled and store secrets in project CI/CD variables.

| Variable | Type | Value |
| --- | --- | --- |
| `MAVEN_CENTRAL_USERNAME` | Variable, Masked | Central Portal token username |
| `MAVEN_CENTRAL_PASSWORD` | Variable, Masked | Central Portal token password |
| `GPG_PRIVATE_KEY` | File | Exported secret signing key |
| `GPG_KEY_FINGERPRINT` | Variable | Full fingerprint of the primary signing key |
| `MAVEN_GPG_PASSPHRASE` | Variable, Masked | Passphrase for an encrypted signing key |

After GitLab Maven publication and dev/stage smoke tests, tag the release commit.
On a protected `7.25.x` tag, play `pipeline:start` and wait for verification to
pass. Play `release:central-publish` to build, sign and upload the public bundle.
Central validates it and publishes automatically. The job succeeds when Central
reports `PUBLISHED`. Its `maven-central-publication.json` artifact records the
deployment ID, source commit, version and last observed state.

If a job stops after uploading, check Central Portal for the existing deployment.
Resume the check by passing its ID as `MAVEN_CENTRAL_DEPLOYMENT_ID` to the manual
job for the same tag. For an upload that returned no ID, use the deployment name
printed in the job log to find it before retrying.

## Run distribution

The Boot 4 build produces `distro/run-4/distro/target/unibpm-engine-run-boot4-<version>.zip` and the matching TAR.GZ. The packaged launch scripts start `unibpm-engine-run-boot4-core.jar`. Run `python3 scripts/ci/smoke_camunda_run.py --boot 4` against the packaged archive before release.

## Security work before publication

- Inspect the patched MyBatis JAR for the embedded OGNL version and verify the supported SQL dialects, including PostgreSQL migration. The release SBOM records the embedded libraries using metadata from that JAR.
- Webapp builds apply open backports from `webapps/frontend/scripts/patches`. The npm audit reports upstream package versions, so match each finding to the patches in the actual browser bundle. Verify Cockpit, Tasklist and Admin before publishing the complete Run distribution.
- Spring Framework 6.2.19 is the last open source Spring Framework 6.2 release. The publisher lists commercial 6.2 fixes for CVE-2026-47884 and CVE-2026-47890. The public release includes the Boot 4 integration. The Boot 3 line remains available internally.

## Release preparation

1. Stage the runtime JARs and consumer POMs under the public Maven coordinates. Verify that published dependency trees resolve the UniBPM artifacts. Rebuild the Run archive and Docker image with UniBPM names and verify the packaged modules.
2. Confirm source scope and provenance for every shipped module. Preserve `LICENSE`, `NOTICE`, upstream attribution and third-party notices. Review the sources included in the artifacts. Tag the release revision in Reunico GitLab and record the build revision it identifies. If also opening the repository, review the intended Git history for secrets, private hosts, release evidence and internal automation. Review workflows and TLS fixtures before enabling public builds. Publish the reviewed history and prepare the public README, contribution instructions and vulnerability reporting route.
3. Build a candidate from the tagged source with access to public dependencies only. Resolve Maven consumers using an empty local repository. Verify the catalogue without Spring Boot, the Boot 4 BOM and parent, and the actual UniBPM application. Verify any third-party modules requested by pilot consumers before declaring them supported.
4. Build SBOMs from the final dependency graph, Run distribution and container. Scan Java and bundled JavaScript dependencies and the container base OS. Update affected dependencies and backport supported fixes. Confirm the use and applicability of findings without an upstream patch before describing the release as fixed. Run REST, Webapp, Keycloak, scripting, async execution and PostgreSQL migration smoke tests. Exercise the previous image against the backed-up baseline for the rollback procedure.
5. Verify `com.unibpm.engine` or its parent namespace `com.unibpm` in [Sonatype Central Portal](https://central.sonatype.org/register/namespace/) and confirm the [publishing tier](https://central.sonatype.org/publish/maven-central-publishing-limits/#company-or-commercial-publishing). Run the Maven Central publication job on the verified tag. Attach the matching Run ZIP and TAR.GZ with checksums and release notes to the release in GitLab.
