#!/usr/bin/env python3
"""Inventory the JVM libraries in the packaged public UniBPM Engine Run ZIP."""

import argparse
from collections import defaultdict
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import quote
from zipfile import ZipFile

from publish_maven_central import FORK_VERSION, ROOT, sha256_file


CORE = "internal/unibpm-engine-run-boot4-core.jar"
INVOICE = "internal/example/unibpm-engine-run-boot4-example-invoice.jar"


def cache_coordinates(cache):
    coordinates = defaultdict(set)
    for path in cache.rglob("*.jar"):
        parts = path.relative_to(cache).parts
        if len(parts) >= 4:
            coordinates[parts[-1]].add((".".join(parts[:-3]), parts[-3], parts[-2]))
    return coordinates


def inspect_libraries(archive, cache):
    index = cache_coordinates(cache)
    libraries = set()

    def inspect_jar(source, jar_path, *, boot_core=False):
        coordinates = set()
        with ZipFile(BytesIO(source.read(jar_path))) as jar:
            for entry in jar.namelist():
                if entry.startswith("META-INF/maven/") and entry.endswith("/pom.properties"):
                    props = dict(
                        line.split("=", 1) for line in jar.read(entry).decode("latin-1").splitlines()
                        if "=" in line and not line.startswith(("#", "!"))
                    )
                    keys = ("groupId", "artifactId", "version")
                    if all(props.get(key) for key in keys):
                        coordinates.add(tuple(props[key] for key in keys))
                if boot_core and entry.startswith("BOOT-INF/lib/") and entry.endswith(".jar"):
                    inspect_jar(jar, entry)
        name = Path(jar_path).name
        stems = {f"{artifact}-{version}" for _, artifact, version in coordinates}
        if not any(name == f"{stem}.jar" or name.startswith(f"{stem}-") for stem in stems):
            cached = index[name]
            if len(cached) == 1:
                coordinates.update(cached)
            elif match := re.fullmatch(r"spring-boot-jarmode-tools-([\w.]+)\.jar", name):
                # The Spring Boot repackager embeds this library inside its own plugin download.
                coordinates.add(("org.springframework.boot", "spring-boot-jarmode-tools", match[1]))
            elif jar_path not in (CORE, INVOICE) or len(coordinates) != 1:
                raise ValueError(f"cannot identify packaged JAR: {jar_path}")
        libraries.update(coordinates)

    with ZipFile(archive) as run:
        inspect_jar(run, CORE, boot_core=True)
        for path in run.namelist():
            if path.endswith(".jar") and path != CORE:
                inspect_jar(run, path)
    required = {
        ("com.unibpm.engine.connect", f"unibpm-engine-connect-{provider}-client", FORK_VERSION)
        for provider in ("http", "soap-http")
    }
    if not required <= libraries:
        raise ValueError("the packaged Run SBOM is missing the HTTP/SOAP connector libraries")
    return sorted(libraries)


def generate(archive, cache, output):
    components = [
        {
            "type": "library", "group": group, "name": artifact, "version": version,
            "purl": f"pkg:maven/{quote(group)}/{quote(artifact)}@{quote(version)}",
        }
        for group, artifact, version in inspect_libraries(archive, cache)
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application", "name": "UniBPM Engine Run", "version": FORK_VERSION,
                "hashes": [{"alg": "SHA-256", "content": sha256_file(archive)}],
            },
        },
        "components": components,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: inventoried {len(components)} Maven libraries from the packaged Run 4 ZIP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven-cache", type=Path, required=True)
    parser.add_argument("--archive", type=Path, default=(
        ROOT / f"distro/run-4/distro/target/unibpm-engine-run-boot4-{FORK_VERSION}.zip"
    ))
    parser.add_argument("--output", type=Path, default=ROOT / "build/reports/unibpm-run-4-sbom.cdx.json")
    args = parser.parse_args()
    generate(args.archive, args.maven_cache, args.output)
