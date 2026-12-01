#!/usr/bin/env python3
"""Inventory the union of the separately resolved Boot 3 and Boot 4 runtimes.

This release inventory is not a claim that both starter lines share one classpath.
"""

import json
import sys
import uuid
from pathlib import Path
from zipfile import ZipFile


def merge(documents: list[dict]) -> dict:
    components: dict[str, dict] = {}
    edges: dict[str, set[str]] = {}
    roots = []
    for document in documents:
        if document.get("bomFormat") != "CycloneDX" or document.get("specVersion") != "1.6":
            raise ValueError("expected CycloneDX 1.6 inputs")
        root = document["metadata"]["component"]
        roots.append(root["bom-ref"])
        for component in [root, *document["components"]]:
            ref = component["bom-ref"]
            if ref in components:
                keys = ("group", "name", "version", "purl", "hashes")
                if any(components[ref].get(k) != component.get(k) for k in keys):
                    raise ValueError(f"conflicting SBOM component identity: {ref}")
            else:
                components[ref] = component
        for dependency in document.get("dependencies", []):
            edges.setdefault(dependency["ref"], set()).update(dependency.get("dependsOn", []))
    aggregate_ref = "unibpm-boot3-and-boot4-release-inventory"
    if aggregate_ref in components:
        raise ValueError("aggregate identity collides with an input component")
    edges[aggregate_ref] = set(roots)
    known = set(components) | {aggregate_ref}
    for ref, targets in edges.items():
        if ref not in known or not targets <= known:
            raise ValueError(f"dangling SBOM dependency: {ref}")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": "urn:uuid:" + str(uuid.uuid4()),
        "version": 1,
        "metadata": {"component": {
            "type": "application", "name": aggregate_ref, "bom-ref": aggregate_ref,
            "description": "Union of separately verified Boot 3 and Boot 4 deployment variants",
        }},
        "components": [components[ref] for ref in sorted(components)],
        "dependencies": [{"ref": ref, "dependsOn": sorted(edges[ref])} for ref in sorted(edges)],
    }


def add_embedded_mybatis_libraries(
    document: dict, jar: Path, *, group_id: str = "org.camunda.bpm", artifact_id: str = "camunda-mybatis",
) -> None:
    components = document["components"]
    mybatis, = (
        component for component in components
        if component.get("group") == group_id and component.get("name") == artifact_id
    )
    dependencies = {item["ref"]: item for item in document["dependencies"]}
    if mybatis["bom-ref"] not in dependencies:
        dependency = {"ref": mybatis["bom-ref"], "dependsOn": []}
        document["dependencies"].append(dependency)
        dependencies[dependency["ref"]] = dependency
    mybatis_dependencies = dependencies[mybatis["bom-ref"]]["dependsOn"]
    with ZipFile(jar) as archive:
        for group, artifact in (
            ("org.mybatis", "mybatis"),
            ("ognl", "ognl"),
            ("org.javassist", "javassist"),
        ):
            metadata = archive.read(f"META-INF/maven/{group}/{artifact}/pom.properties").decode()
            coordinate = dict(line.split("=", 1) for line in metadata.splitlines()
                              if line and not line.startswith("#"))
            if (coordinate["groupId"], coordinate["artifactId"]) != (group, artifact):
                raise ValueError(f"wrong embedded {artifact} Maven metadata in {jar}")
            version = coordinate["version"]
            existing = next(
                (component for component in components
                 if (component.get("group"), component.get("name"), component.get("version"))
                 == (group, artifact, version)),
                None,
            )
            if existing is None:
                purl = f"pkg:maven/{group}/{artifact}@{version}"
                existing = {
                    "type": "library", "bom-ref": purl, "purl": purl,
                    "group": group, "name": artifact, "version": version,
                    "licenses": [{"license": {"id": "Apache-2.0"}}],
                    "description": "Upstream component included in the patched MyBatis JAR",
                }
                components.append(existing)
            mybatis_dependencies.append(existing["bom-ref"])
    mybatis_dependencies[:] = sorted(set(mybatis_dependencies))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("usage: merge_release_sboms.py BOOT3.json BOOT4.json MYBATIS.jar OUTPUT.json")
    documents = [json.loads(Path(p).read_text()) for p in sys.argv[1:3]]
    aggregate = merge(documents)
    add_embedded_mybatis_libraries(aggregate, Path(sys.argv[3]))
    Path(sys.argv[4]).write_text(json.dumps(aggregate, indent=2) + "\n")
