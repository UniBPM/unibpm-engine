# GitLab Maven Registry publication scope

The GitLab Maven Registry publishes the 47 coordinates in `ci/maven-publication-allowlist.txt`. Maven Central and GitLab share the 31 runtime libraries, both BOMs, and the Spring Boot 4 application parent. Both registries use the same staged POMs, primary JARs, and Sources and Javadoc JARs for these coordinates. GitLab also publishes 13 build POMs. [Public Maven integration](INTEGRATION.md).

Each allowlist entry identifies the reactor output and its source classifier. The [coordinate map](../ci/public-maven-coordinate-map.txt) defines its published layout. The generated `build/reports/publication-manifest.txt` and `.json` must match the allowlist before release.

The shared `unibpm-engine-bom` manages exactly the 31 runtime coordinates. It deliberately does not advertise retained source modules, build-only artifacts, test utilities, distributions, legacy Javax artifacts, or Enterprise Edition artifacts.

The release staging step publishes the Jakarta Webapp reactor's `classes` attachment as the primary JAR in both registries.

```text
com.unibpm.engine.webapp:unibpm-engine-webapp-jakarta-classes:jar:7.25.3
```

The module's main WAR is not approved and must not be uploaded. The Webjar produced from that WAR at build time is independently approved because it is a required compile dependency of `unibpm-engine-spring-boot-starter-4-webapp`:

```text
com.unibpm.engine.webapp:unibpm-engine-webapp-webjar:jar:7.25.3
```

Building an artifact, installing it into a local Maven repository, or seeing it in the verification reactor does not authorize publication. Only exact allowlist membership does.

## Standalone Run distribution

The `:camunda-bpm-run-4` verification root builds ZIP and TAR.GZ archives
for GitHub Releases. The core, security and optional Run modules are internal
assembly inputs. [Build and launch guide](BUILDING.md).
