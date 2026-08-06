# Maven publication scope

The publication boundary for `7.24.0-unibpm.1` is deny-by-default. `ci/maven-publication-allowlist.txt` is the authoritative, machine-verified list and contains exactly 36 entries: 23 runtime artifacts and 13 supporting POM artifacts.

Each entry records its module path, Maven coordinate, version, packaging, classifier, expected local output, publication reason, and consumer dependency path. `build/reports/publication-manifest.txt` and `.json` are generated from this file and must be current before any future release job can start.

The supported BOM manages exactly the 23 runtime coordinates. It deliberately does not advertise retained source modules, build-only artifacts, test utilities, distributions, legacy Javax artifacts, or Enterprise Edition artifacts.

The Jakarta Webapp is classifier-sensitive. The only approved coordinate is:

```text
org.camunda.bpm.webapp:camunda-webapp-jakarta:jar:classes:7.24.0-unibpm.1
```

The module's main WAR is not approved and must not be uploaded.

Building an artifact, installing it into a local Maven repository, or seeing it in the verification reactor does not authorize publication. Only exact allowlist membership does.
