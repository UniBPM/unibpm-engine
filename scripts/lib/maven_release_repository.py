"""Use the staged Maven payload for the coordinates shared by both registries."""

import shutil
from pathlib import Path, PurePosixPath

from check_maven_repository import sha256_file
from fork_release import ROOT


CONSUMER_POMS = {
    "unibpm-engine-bom", "unibpm-engine-bom-spring-boot-4", "unibpm-engine-spring-boot-4-parent",
}


def shared_coordinate(row: dict[str, str]) -> bool:
    return row["kind"] == "runtime" or row["artifact_id"] in CONSUMER_POMS


def artifact_stem(row: dict[str, str]) -> PurePosixPath:
    group, artifact, version = (row[key] for key in ("group_id", "artifact_id", "version"))
    return PurePosixPath(*group.split("."), artifact, version, f"{artifact}-{version}")


def shared_files(repository: Path, rows: list[dict[str, str]], *, include_docs: bool) -> list[str]:
    expected = set()
    for row in rows:
        if shared_coordinate(row):
            stem = artifact_stem(row)
            expected.add(f"{stem}.pom")
            if row["kind"] == "runtime":
                expected.add(f"{stem}.jar")
                if include_docs:
                    expected.update((f"{stem}-sources.jar", f"{stem}-javadoc.jar"))
    actual = {file.relative_to(repository).as_posix() for file in repository.rglob("*")
              if file.is_file() and file.suffix in (".jar", ".pom")}
    if not expected or actual != expected:
        raise ValueError(f"shared Maven files differ from the allowlist: "
                         f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}")
    return sorted(expected)


def stage_gitlab_repository(
    shared: Path, output: Path, rows: list[dict[str, str]], *, include_docs: bool, source: Path = ROOT,
) -> None:
    paths = shared_files(shared, rows, include_docs=include_docs)
    shutil.copytree(shared, output)
    for row in rows:
        if not shared_coordinate(row):
            pom = output / f"{artifact_stem(row)}.pom"
            pom.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / row["module_path"] / "pom.xml", pom)
    for relative in paths:
        counterpart = output / relative
        if not counterpart.is_file() or sha256_file(shared / relative) != sha256_file(counterpart):
            raise ValueError(f"GitLab and Central payloads differ for {relative}")
