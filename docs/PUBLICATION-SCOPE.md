# Maven publication scope

The publication boundary is deny-by-default. `ci/maven-publication-allowlist.txt` is the authoritative, machine-verified list and contains exactly 46 entries: 30 runtime artifacts and 16 supporting POM artifacts.

Each entry records its module path, Maven coordinate, version, packaging, classifier, expected local output, publication reason, and consumer dependency path. `build/reports/publication-manifest.txt` and `.json` are generated from this file and must be current before any future release job can start.

The shared `camunda-bom` manages exactly the 30 runtime coordinates. It deliberately does not advertise retained source modules, build-only artifacts, test utilities, distributions, legacy Javax artifacts, or Enterprise Edition artifacts.

The Jakarta Webapp is classifier-sensitive. The only approved coordinate is:

```text
org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:7.25.1
```

The module's main WAR is not approved and must not be uploaded. The Webjar produced from that WAR at build time is independently approved because it is a required compile dependency of `camunda-bpm-spring-boot-starter-webapp`:

```text
org.camunda.bpm.webapp:camunda-webapp-webjar:jar:7.25.1
```

The original 23-coordinate model omitted this propagating edge and could not resolve in a fresh consumer cache. The corrected 24-coordinate runtime closure includes it without adding another parent or runtime dependency.

Building an artifact, installing it into a local Maven repository, or seeing it in the verification reactor does not authorize publication. Only exact allowlist membership does.

## Standalone Run distribution

Camunda BPM Run for Boot 3 and Boot 4 is built separately as ZIP/TAR.GZ. The
verification roots `:camunda-bpm-run` and `:camunda-bpm-run-4` do not add Maven
publication coordinates or BOM entries. Its core, security and optional module artifacts are internal
assembly inputs. See [BUILDING.md](BUILDING.md).
