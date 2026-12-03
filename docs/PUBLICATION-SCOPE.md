# GitLab Maven Registry publication scope

The internal GitLab Maven Registry uses the validated allowlist in `ci/maven-publication-allowlist.txt`. It defines 47 entries, including 31 runtime artifacts and 16 supporting POM artifacts. Public Maven Central coordinates are documented separately. [Public Maven integration](INTEGRATION.md).

Each entry records its module path, Maven coordinate, version, packaging, classifier, expected local output, publication reason, and consumer dependency path. `build/reports/publication-manifest.txt` and `.json` are generated from this file and must be current before any future release job can start.

The shared `unibpm-engine-bom` manages exactly the 31 runtime coordinates. It deliberately does not advertise retained source modules, build-only artifacts, test utilities, distributions, legacy Javax artifacts, or Enterprise Edition artifacts.

The Jakarta Webapp is classifier-sensitive. The only approved coordinate is:

```text
com.unibpm.engine.webapp:unibpm-engine-webapp-jakarta-classes:jar:classes:7.25.3
```

The module's main WAR is not approved and must not be uploaded. The Webjar produced from that WAR at build time is independently approved because it is a required compile dependency of `unibpm-engine-spring-boot-starter-4-webapp`:

```text
com.unibpm.engine.webapp:unibpm-engine-webapp-webjar:jar:7.25.3
```

The original 23-coordinate model omitted this propagating edge and could not resolve in a fresh consumer cache. The corrected 24-coordinate runtime closure includes it without adding another parent or runtime dependency.

Building an artifact, installing it into a local Maven repository, or seeing it in the verification reactor does not authorize publication. Only exact allowlist membership does.

## Standalone Run distribution

The `:camunda-bpm-run-4` verification root builds ZIP and TAR.GZ archives
for GitHub Releases. The core, security and optional Run modules are internal
assembly inputs. [Build and launch guide](BUILDING.md).
