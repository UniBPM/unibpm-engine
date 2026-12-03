#!/usr/bin/env python3
"""Stage the UniBPM Maven runtime and consumer POMs in a local file repository."""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from fork_release import (  # noqa: E402
    FORK_VERSION,
    NS,
    ROOT,
    child_text,
    internal_coordinates,
    pom_identity,
    pom_roots,
    read_allowlist,
)
from public_maven_signing import sign_artifact  # noqa: E402


PUBLIC_GROUP = "com.unibpm.engine"
PUBLIC_PROJECT_URL = "https://github.com/UniBPM/unibpm-engine"
PUBLIC_SCOPES = {"shared", "boot4"}
CONSUMER_POMS = {
    "unibpm-engine-bom", "unibpm-engine-bom-spring-boot-4", "unibpm-engine-spring-boot-4-parent",
}
MAVEN_NS = NS["m"]
ET.register_namespace("", MAVEN_NS)


def tag(name: str) -> str:
    return f"{{{MAVEN_NS}}}{name}"


def set_value(element: ET.Element, name: str, text: str) -> None:
    child = element.find(tag(name))
    if child is None:
        child = ET.SubElement(element, tag(name))
    child.text = text


def coordinate(element: ET.Element) -> tuple[str, str]:
    return child_text(element, "groupId"), child_text(element, "artifactId")


def public_group_id(source_group_id: str) -> str:
    if source_group_id == PUBLIC_GROUP or source_group_id.startswith(PUBLIC_GROUP + "."):
        return source_group_id
    if source_group_id == "org.camunda.bpm" or source_group_id.startswith("org.camunda.bpm."):
        return PUBLIC_GROUP + source_group_id.removeprefix("org.camunda.bpm")
    if source_group_id in {"org.camunda.commons", "org.camunda.connect", "org.camunda.spin"}:
        return PUBLIC_GROUP + source_group_id.removeprefix("org.camunda")
    raise ValueError(f"no public group for {source_group_id}")


def read_coordinate_map(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    lines = (line for line in (ROOT / "ci/public-maven-coordinate-map.txt").read_text().splitlines()
             if line and not line.startswith("#"))
    mapped = list(csv.DictReader(lines, delimiter="|"))
    source = {(row["source_group_id"], row["source_artifact_id"]): row for row in mapped}
    targets = {row["target_artifact_id"] for row in mapped}
    expected = {(row["group_id"], row["artifact_id"]): row["classifier"] for row in rows}
    if (len(mapped) != len(source) or len(mapped) != len(targets) or set(source) != set(expected)):
        raise ValueError("public coordinate map must cover every allowlisted artifact exactly once")
    for key, row in source.items():
        name = row["target_artifact_id"]
        engine = key == (PUBLIC_GROUP, "unibpm-engine")
        valid_name = name == "unibpm-engine" if engine else name.startswith("unibpm-engine-")
        if (row["target_group_id"] != public_group_id(key[0]) or not valid_name
                or (key[0] == row["target_group_id"] and name != key[1])
                or not all(part.isalnum() for part in name.split("-"))
                or row["target_classifier"] != "-" or row["source_classifier"] != expected[key]
                or row["scope"] not in PUBLIC_SCOPES):
            raise ValueError(f"invalid public coordinate for {key}")
    return source


def write_dependencies(
    source: ET.Element,
    output: ET.Element,
    published: dict[tuple[str, str], dict[str, str]],
    owned: set[tuple[str, str]],
    *,
    management: bool = False,
) -> None:
    for original in source:
        dependency = copy.deepcopy(original)
        key = coordinate(dependency)
        scope = child_text(dependency, "scope", "compile")
        if scope == "test":
            continue
        if scope == "system":
            raise ValueError(f"system dependency cannot be staged: {key}")
        # Ignore dependency management for inactive Mule test modules.
        if management and child_text(dependency, "version") == "${mule.version}":
            continue
        if key in owned:
            mapped = published.get(key)
            classifier = child_text(dependency, "classifier")
            expected_classifier = mapped["source_classifier"] if mapped else "-"
            if mapped is None or (classifier or "-") != expected_classifier:
                if management:
                    continue
                raise ValueError(f"dependency outside the public Maven artifacts: {key}:{classifier}")
            set_value(dependency, "groupId", mapped["target_group_id"])
            set_value(dependency, "artifactId", mapped["target_artifact_id"])
            set_value(dependency, "version", FORK_VERSION)
            if classifier:
                dependency.remove(dependency.find(tag("classifier")))
        exclusions = dependency.find(tag("exclusions"))
        if exclusions is not None:
            for exclusion in list(exclusions):
                original_coordinate = coordinate(exclusion)
                mapped = published.get(original_coordinate)
                if mapped and (mapped["target_group_id"], mapped["target_artifact_id"]) != original_coordinate:
                    renamed = copy.deepcopy(exclusion)
                    set_value(renamed, "groupId", mapped["target_group_id"])
                    set_value(renamed, "artifactId", mapped["target_artifact_id"])
                    exclusions.append(renamed)
        output.append(dependency)


def make_pom(
    row: dict[str, str],
    public_coordinate: tuple[str, str],
    model: ET.Element,
    published: dict[tuple[str, str], dict[str, str]],
    owned: set[tuple[str, str]],
    project_url: str,
    scm_tag: str,
) -> bytes:
    group, artifact = public_coordinate
    if row["kind"] == "runtime":
        pom = ET.Element(tag("project"))
        set_value(pom, "modelVersion", "4.0.0")
        for path in ("m:dependencyManagement/m:dependencies", "m:dependencies"):
            dependencies = model.find(path, NS)
            if dependencies is None:
                continue
            management = "/" in path
            parent = ET.SubElement(pom, tag("dependencyManagement")) if management else pom
            write_dependencies(dependencies, ET.SubElement(parent, tag("dependencies")),
                               published, owned, management=management)
        if any("${" in (element.text or "") for element in pom.iter()):
            raise ValueError(f"effective dependencies contain an unresolved expression: {artifact}")
    else:
        pom = ET.parse(ROOT / row["expected_output"]).getroot()
        parent = pom.find(tag("parent"))
        if parent is not None and coordinate(parent) in owned:
            pom.remove(parent)
        managed = pom.find("m:dependencyManagement/m:dependencies", NS)
        original = copy.deepcopy(managed)
        managed.clear()
        write_dependencies(original, managed, published, owned, management=True)
    set_value(pom, "groupId", group)
    set_value(pom, "artifactId", artifact)
    set_value(pom, "version", FORK_VERSION)
    set_value(pom, "name", f"UniBPM Engine - {artifact.removeprefix('unibpm-')}")
    set_value(pom, "description", row["publication_reason"])
    set_value(pom, "url", project_url)
    if pom.find(tag("licenses")) is None:
        licenses = model.find(tag("licenses"))
        if licenses is None or not len(licenses):
            raise ValueError(f"license metadata is missing: {artifact}")
        pom.append(copy.deepcopy(licenses))

    for name in ("developers", "scm"):
        original = pom.find(tag(name))
        if original is not None:
            pom.remove(original)
    developers = ET.SubElement(pom, tag("developers"))
    developer = ET.SubElement(developers, tag("developer"))
    set_value(developer, "id", "reunico")
    set_value(developer, "name", "UniBPM Engine maintainers")
    set_value(developer, "organization", "Reunico")
    set_value(developer, "organizationUrl", "https://reunico.com")
    scm = ET.SubElement(pom, tag("scm"))
    set_value(scm, "connection", f"scm:git:{project_url}.git")
    set_value(scm, "developerConnection", f"scm:git:{project_url}.git")
    set_value(scm, "tag", scm_tag)
    set_value(scm, "url", project_url)
    ET.indent(pom, space="  ")
    return ET.tostring(pom, encoding="utf-8", xml_declaration=True) + b"\n"


def stage_jar(
    source: Path, destination: Path, row: dict[str, str], public_coordinate: tuple[str, str], pom: bytes,
) -> None:
    group, artifact = public_coordinate
    old_prefix = f"META-INF/maven/{row['group_id']}/{row['artifact_id']}/"
    new_prefix = f"META-INF/maven/{group}/{artifact}/"
    metadata = {
        old_prefix + "pom.xml": pom,
        old_prefix + "pom.properties": (
            f"artifactId={artifact}\ngroupId={group}\nversion={FORK_VERSION}\n".encode("ascii")
        ),
    }
    with ZipFile(source) as input_jar:
        names = input_jar.namelist()
        if len(names) != len(set(names)) or not metadata.keys() <= set(names):
            raise ValueError(f"invalid Maven metadata or duplicate archive entries: {source}")
        origin = ET.parse(io.BytesIO(input_jar.read(old_prefix + "pom.xml"))).getroot()
        if pom_identity(origin)[:3] != (row["group_id"], row["artifact_id"], FORK_VERSION):
            raise ValueError(f"JAR identity does not match the release allowlist: {source}")
        for name in names:
            path = Path(name)
            if path.parent == Path("META-INF") and (
                path.suffix.upper() in {".SF", ".RSA", ".DSA", ".EC"} or path.name.upper().startswith("SIG-")
            ):
                raise ValueError(f"signed JAR must be rebuilt before staging: {source}")
            if old_prefix != new_prefix and name.startswith(new_prefix):
                raise ValueError(f"JAR already contains public metadata: {source}")
        with ZipFile(destination, "w") as output_jar:
            for entry in input_jar.infolist():
                if old_prefix != new_prefix and entry.is_dir() and (
                    entry.filename == old_prefix or entry.filename + row["artifact_id"] + "/" == old_prefix
                ):
                    continue
                name = entry.filename
                content = metadata[name] if name in metadata else input_jar.read(entry)
                if name in metadata:
                    entry.filename = new_prefix + name.rsplit("/", 1)[-1]
                output_jar.writestr(entry, content)


def write_attachment(
    destination: Path,
    row: dict[str, str],
    public_coordinate: tuple[str, str],
    pom: bytes,
    inputs: list[tuple[Path, str]],
    required_suffix: str | None,
    extra: dict[str, bytes] | None = None,
) -> None:
    group, artifact = public_coordinate
    old_metadata = f"META-INF/maven/{row['group_id']}/{row['artifact_id']}/"
    public_metadata = f"META-INF/maven/{group}/{artifact}/"
    with ZipFile(destination, "w", ZIP_DEFLATED) as output:
        for source, prefix in inputs:
            with ZipFile(source) as archive:
                for member in archive.infolist():
                    name = member.filename
                    if member.is_dir() or name.startswith(old_metadata) or not name.startswith(prefix):
                        continue
                    if name in output.NameToInfo:
                        raise ValueError(f"duplicate attachment entry: {source.name}: {name}")
                    output.writestr(member, archive.read(member))
        for name, content in (extra or {}).items():
            if name in output.NameToInfo:
                if output.read(name) != content:
                    raise ValueError(f"conflicting attachment entry: {destination.name}: {name}")
            else:
                output.writestr(name, content)
        if required_suffix and not any(name.endswith(required_suffix) for name in output.namelist()):
            raise ValueError(f"missing {required_suffix} content in {destination.name}")
        output.writestr(public_metadata + "pom.xml", pom)
        output.writestr(
            public_metadata + "pom.properties",
            f"artifactId={artifact}\ngroupId={group}\nversion={FORK_VERSION}\n",
        )


def stage_attachments(
    stem: Path, row: dict[str, str], public_coordinate: tuple[str, str],
    pom: bytes, model: ET.Element, project_url: str,
) -> None:
    target = (ROOT / row["expected_output"]).parent
    source_artifact = row["artifact_id"]
    source_destination = Path(f"{stem}-sources.jar")
    javadoc_destination = Path(f"{stem}-javadoc.jar")
    if source_artifact == "unibpm-engine-mybatis":
        docs = target / "public-docs"
        embedded = ("org/apache/ibatis/ognl/", "org/apache/ibatis/javassist/")
        embedded_sources = docs / "embedded-library-sources.jar"
        with ZipFile(embedded_sources) as donor:
            for prefix in embedded:
                if not any(name.startswith(prefix) and name.endswith(".java") for name in donor.namelist()):
                    raise ValueError(f"MyBatis donor Sources JAR is missing Java sources under {prefix}")
        attribution = "META-INF/UNIBPM-MYBATIS-NOTICE"
        with ZipFile(ROOT / row["expected_output"]) as runtime:
            notices = {name: runtime.read(name) for name in ("META-INF/LICENSE", "META-INF/NOTICE", attribution)}
        write_attachment(
            source_destination, row, public_coordinate, pom,
            [(docs / "mapper-sources.jar", ""),
             *((embedded_sources, prefix) for prefix in embedded)],
            ".java", notices,
        )
        # Retain the same attribution on the Javadoc attachment.
        write_attachment(javadoc_destination, row, public_coordinate, pom, [(docs / "mapper-javadoc.jar", "")],
                         "index.html", notices)
    elif source_artifact in {"unibpm-engine-webapp-webjar", "unibpm-engine-spring-boot-starter-4-webapp"}:
        readme = (
            f"# {public_coordinate[1]}\n\n"
            "This artifact packages resources or dependencies and contains no Java API.\n"
            f"See the [UniBPM Engine repository]({project_url}) for documentation.\n"
        ).encode()
        notices = {name: (ROOT / name).read_bytes() for name in ("LICENSE", "NOTICE")}
        sources = {"README.md": readme, **notices}
        if source_artifact == "unibpm-engine-webapp-webjar":
            prefix = "webapps/frontend/"
            # Include versioned sources and the reviewed, locally added security backports.
            paths = subprocess.check_output(["git", "ls-files", "-z", "--", prefix], cwd=ROOT)
            names = {path for path in paths.decode().split("\0") if path and not path.endswith("/.npmrc")}
            names.add(prefix + "scripts/apply-browser-security-patches.js")
            names.update(patch.relative_to(ROOT).as_posix()
                         for patch in (ROOT / prefix / "scripts/patches").glob("*.patch"))
            for name in sorted(names):
                path = ROOT / name
                if path.is_symlink():
                    raise ValueError(f"symlink in browser sources: {name}")
                sources[name.removeprefix(prefix)] = path.read_bytes()
        write_attachment(source_destination, row, public_coordinate, pom, [], None, sources)
        write_attachment(javadoc_destination, row, public_coordinate, pom, [], None,
                         {"README.md": readme, **notices})
    else:
        final_name = model.findtext("m:build/m:finalName", namespaces=NS) or f"{source_artifact}-{FORK_VERSION}"
        write_attachment(source_destination, row, public_coordinate, pom,
                         [(target / f"{final_name}-sources.jar", "")], ".java")
        write_attachment(javadoc_destination, row, public_coordinate, pom,
                         [(target / f"{final_name}-javadoc.jar", "")], "index.html")


def prepare(
    effective_pom: Path,
    output: Path,
    project_url: str = PUBLIC_PROJECT_URL,
    *,
    scm_tag: str = FORK_VERSION,
    include_docs: bool = False,
    signing_key: str | None = None,
    signing_passphrase: str | None = None,
) -> None:
    if signing_key and not include_docs:
        raise ValueError("signing requires --with-documentation")
    project_url = project_url.rstrip("/")
    parsed_url = urlsplit(project_url)
    if (parsed_url.scheme != "https" or not parsed_url.hostname or not parsed_url.path
            or parsed_url.username is not None or parsed_url.query or parsed_url.fragment
            or project_url.endswith(".git") or any(c.isspace() for c in project_url)):
        raise ValueError("project URL must be an HTTPS Git repository web URL")
    if subprocess.run(["git", "check-ref-format", f"refs/tags/{scm_tag}"], check=False).returncode:
        raise ValueError("SCM tag must be a valid Git tag name")
    if output.exists():
        raise ValueError(f"output repository already exists: {output}")
    rows = read_allowlist()
    if {row["version"] for row in rows} != {FORK_VERSION}:
        raise ValueError("staging inputs span unexpected Maven versions")
    mapping = read_coordinate_map(rows)
    owned = internal_coordinates(pom_roots())
    selected = [
        row for row in rows
        if mapping[(row["group_id"], row["artifact_id"])]["scope"] in PUBLIC_SCOPES
        and (row["kind"] == "runtime" or row["artifact_id"] in CONSUMER_POMS)
    ]
    published = {(row["group_id"], row["artifact_id"]): mapping[(row["group_id"], row["artifact_id"])]
                 for row in selected}
    effective = ET.parse(effective_pom).getroot()
    models = {pom_identity(model)[:3]: model for model in effective if model.tag == tag("project")}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".unibpm-public-maven-", dir=output.parent) as temp:
        staging = Path(temp) / "repository"
        for row in selected:
            key = (row["group_id"], row["artifact_id"])
            model = models.get((*key, FORK_VERSION))
            if model is None:
                raise ValueError(f"missing effective POM for {key}:{FORK_VERSION}")
            mapped = published[key]
            group, artifact = mapped["target_group_id"], mapped["target_artifact_id"]
            public_coordinate = (group, artifact)
            directory = staging / Path(*group.split(".")) / artifact / FORK_VERSION
            directory.mkdir(parents=True)
            stem = directory / f"{artifact}-{FORK_VERSION}"
            pom = make_pom(row, public_coordinate, model, published, owned, project_url, scm_tag)
            Path(f"{stem}.pom").write_bytes(pom)
            if row["kind"] == "runtime":
                stage_jar(ROOT / row["expected_output"], Path(f"{stem}.jar"), row, public_coordinate, pom)
                if include_docs:
                    stage_attachments(stem, row, public_coordinate, pom, model, project_url)
        inputs = sorted(file for file in staging.rglob("*") if file.is_file())
        for file in inputs:
            data = file.read_bytes()
            for algorithm in ("md5", "sha1"):
                digest = hashlib.new(algorithm, data, usedforsecurity=False).hexdigest()
                Path(f"{file}.{algorithm}").write_text(digest + "\n", encoding="ascii")
            if signing_key:
                sign_artifact(file, signing_key, signing_passphrase)
        staging.rename(output)
    print(f"Staged {len(selected)} UniBPM coordinates at {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effective-pom", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--project-url", default=PUBLIC_PROJECT_URL)
    parser.add_argument("--scm-tag", default=FORK_VERSION, help="Git tag recorded in the generated POMs")
    parser.add_argument("--with-documentation", action="store_true")
    parser.add_argument("--signing-key", help="OpenPGP key fingerprint available to GPG")
    parser.add_argument("--signing-passphrase-stdin", action="store_true",
                        help="Read a one-line GPG passphrase from standard input")
    args = parser.parse_args()
    if args.signing_passphrase_stdin and not args.signing_key:
        parser.error("--signing-passphrase-stdin requires --signing-key")
    passphrase = sys.stdin.readline().rstrip("\n") if args.signing_passphrase_stdin else None
    try:
        prepare(args.effective_pom, args.output.absolute(), args.project_url,
                scm_tag=args.scm_tag, include_docs=args.with_documentation, signing_key=args.signing_key,
                signing_passphrase=passphrase)
    except (ValueError, OSError, ET.ParseError, BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
