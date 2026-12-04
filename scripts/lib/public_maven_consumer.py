"""Exercise the public engine, its integrations and consumer dependency rules."""

from html import escape
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from check_maven_repository import sha256_file
from fork_release import BASE_VERSION, FORK_VERSION, ROOT, verify_consumer_tomcat, verify_keycloak_http_components


GROUP = "com.unibpm.engine"
PUBLIC_CACHE_PATH = Path("com/unibpm/engine")
MODES = ("embedded", "boot4-bom", "boot4-parent")
EXTENSION_MODE = "embedded-extensions"
CONFLICT_MODE = "transitive-conflict"
UPSTREAM_SPRING = "org.camunda.bpm", "camunda-engine-spring-6", BASE_VERSION
UPSTREAM_KEYCLOAK = "org.camunda.bpm.extension", "camunda-platform-7-keycloak", "7.24.0"
PROCESS_COVERAGE = (
    "org.camunda.community.process_test_coverage", "camunda-process-test-coverage-junit5-platform-7", "3.0.0",
)
FIXTURES = ROOT / "scripts/tests/fixtures/public-maven"
BOOT_TESTS = ROOT / "spring-boot-4-starter/starter-webapp/src/test/java/org/unibpm/verification"
KEYCLOAK_TESTS = ROOT / "extensions/keycloak-spring-7/src/test/java/org/unibpm/verification"
DMN_FIXTURE = (ROOT / "engine/src/test/resources/org/camunda/bpm/engine/test/api/multitenancy"
               / "simpleDecisionTable.dmn")


def dependency(group: str, artifact: str, extra: str = "") -> str:
    return (f"<dependency><groupId>{group}</groupId><artifactId>{artifact}</artifactId>"
            f"{extra}</dependency>")


def write_pom(target: Path, repository: Path, mode: str) -> None:
    parent = ""
    management = ""
    version = f"<version>{FORK_VERSION}</version>"
    dependencies = [dependency("junit", "junit", "<version>4.13.2</version><scope>test</scope>")]
    if mode in {"embedded", EXTENSION_MODE, CONFLICT_MODE}:
        bom = "unibpm-engine-bom"
        dependencies.extend((
            dependency(GROUP, "unibpm-engine"),
            dependency("com.h2database", "h2", "<version>2.4.240</version><scope>test</scope>"),
        ))
        if mode == "embedded":
            dependencies.extend((
                dependency(GROUP, "unibpm-engine-plugin-spin"),
                dependency(f"{GROUP}.spin", "unibpm-engine-spin-dataformat-xml-dom-jakarta"),
                dependency(GROUP, "unibpm-engine-plugin-connect"),
                dependency(f"{GROUP}.connect", "unibpm-engine-connect-http-client"),
                dependency(f"{GROUP}.connect", "unibpm-engine-connect-soap-http-client"),
            ))
        elif mode == EXTENSION_MODE:
            dependencies.extend((
                dependency(*UPSTREAM_KEYCLOAK[:2], f"<version>{UPSTREAM_KEYCLOAK[2]}</version>"
                           "<exclusions><exclusion><groupId>org.camunda.commons</groupId>"
                           "<artifactId>camunda-commons-logging</artifactId></exclusion></exclusions>"),
                dependency("org.springframework", "spring-web", "<version>7.0.11</version>"),
                dependency(*PROCESS_COVERAGE[:2], f"<version>{PROCESS_COVERAGE[2]}</version><scope>test</scope>"),
            ))
        else:
            dependencies.append(dependency(*UPSTREAM_SPRING[:2], f"<version>{UPSTREAM_SPRING[2]}</version>"))
    else:
        bom = "unibpm-engine-bom-spring-boot-4"
        dependencies.extend((
            dependency(f"{GROUP}.springboot", "unibpm-engine-spring-boot-starter-4-rest"),
            dependency(f"{GROUP}.springboot", "unibpm-engine-spring-boot-starter-4-webapp"),
            dependency(f"{GROUP}.extension", "unibpm-engine-keycloak-spring-7"),
            dependency(f"{GROUP}.spin", "unibpm-engine-spin-dataformat-json-jackson"),
            dependency(GROUP, "unibpm-engine-plugin-spin"),
            dependency(f"{GROUP}.model", "unibpm-engine-bpmn-model"),
            dependency("org.apache.httpcomponents.core5", "httpcore5-h2"),
            dependency("org.springframework.boot", "spring-boot-starter-jdbc"),
            dependency("org.springframework.boot", "spring-boot-starter-actuator"),
            dependency("com.h2database", "h2", "<scope>test</scope>"),
        ))
    if mode == "boot4-parent":
        parent = (f"<parent><groupId>{GROUP}</groupId>"
                  f"<artifactId>unibpm-engine-spring-boot-4-parent</artifactId>{version}"
                  "<relativePath/></parent>")
    else:
        imported = dependency(GROUP, bom, version + "<type>pom</type><scope>import</scope>")
        management = f"<dependencyManagement><dependencies>{imported}</dependencies></dependencyManagement>"
    enforcer = (FIXTURES / "maven-enforcer-plugin.xml").read_text(encoding="utf-8").strip()
    target.write_text(f'''<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  {parent}
  <groupId>org.unibpm.verification</groupId>
  <artifactId>public-maven-consumer-{mode}</artifactId>
  <version>1</version>
  <properties>
    <maven.compiler.release>17</maven.compiler.release>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>
  <repositories><repository>
    <id>unibpm-public-release-candidate</id>
    <url>{escape(repository.as_uri())}</url>
    <releases><checksumPolicy>fail</checksumPolicy></releases>
    <snapshots><enabled>false</enabled></snapshots>
  </repository></repositories>
  {management}
  <dependencies>{''.join(dependencies)}</dependencies>
  <build><plugins>
    {enforcer}
    <plugin><artifactId>maven-compiler-plugin</artifactId><version>3.14.1</version></plugin>
    <plugin><artifactId>maven-surefire-plugin</artifactId><version>3.5.6</version>
      <configuration><failIfNoTests>true</failIfNoTests></configuration>
    </plugin>
  </plugins></build>
</project>
''', encoding="utf-8")


def verify_resolution(tree: str, cache: Path, repository: Path, mode: str) -> None:
    entries = [line.lstrip(" |+\\-") for line in tree.splitlines()[1:]]
    if mode == EXTENSION_MODE:
        for (group, artifact, version), scope in ((UPSTREAM_KEYCLOAK, "compile"), (PROCESS_COVERAGE, "test")):
            expected = f"{group}:{artifact}:jar:{version}:{scope}"
            if entries.count(expected) != 1:
                raise ValueError(f"{mode} did not resolve exactly one {expected}")
            entries.remove(expected)
    engine = f"{GROUP}:unibpm-engine:jar:{FORK_VERSION}:compile"
    if entries.count(engine) != 1 or any(re.match(r"org\.camunda\.(?:bpm|commons|spin|connect)[.:]", entry)
                                         for entry in entries):
        raise ValueError(f"{mode} must resolve one UniBPM engine and no Camunda fork dependencies")
    if "org.mybatis:mybatis:" in tree:
        raise ValueError(f"{mode} resolved upstream MyBatis alongside the fork")
    if mode in {"boot4-bom", "boot4-parent"}:
        verify_consumer_tomcat(tree)
        verify_keycloak_http_components(tree)
    public_cache = cache / PUBLIC_CACHE_PATH
    engine_jar = public_cache / "unibpm-engine" / FORK_VERSION / f"unibpm-engine-{FORK_VERSION}.jar"
    if not engine_jar.is_file():
        raise ValueError(f"{mode} did not populate the isolated cache with the engine JAR")
    for resolved in public_cache.rglob("*"):
        if resolved.suffix in {".jar", ".pom"}:
            candidate = repository / resolved.relative_to(cache)
            if not candidate.is_file() or sha256_file(resolved) != sha256_file(candidate):
                raise ValueError(f"{mode} did not resolve {resolved.name} from the public ZIP")


def maven_command(pom: Path, cache: Path) -> list[str]:
    return ["./mvnw", "-B", "-ntp", "-f", str(pom), f"-Dmaven.repo.local={cache}"]


def dependency_tree(tree: Path) -> list[str]:
    return ["org.apache.maven.plugins:maven-dependency-plugin:3.9.0:tree", f"-DoutputFile={tree}"]


def verify_mixed_repositories(central: Path, gitlab: Path, work: Path) -> None:
    probe = work / "mixed-registries"
    probe.mkdir()
    cache = work / "maven-cache"
    pom = probe / "pom.xml"
    classpath = probe / "classpath.txt"
    bom = dependency(GROUP, "unibpm-engine-bom",
                     f"<version>{FORK_VERSION}</version><type>pom</type><scope>import</scope>")
    webapp = dependency(f"{GROUP}.webapp", "unibpm-engine-webapp-jakarta-classes")
    bom_file = PUBLIC_CACHE_PATH / f"unibpm-engine-bom/{FORK_VERSION}/unibpm-engine-bom-{FORK_VERSION}.pom"
    webapp_file = (PUBLIC_CACHE_PATH / f"webapp/unibpm-engine-webapp-jakarta-classes/{FORK_VERSION}/"
                   f"unibpm-engine-webapp-jakarta-classes-{FORK_VERSION}.jar")
    gitlab_repo = ("unibpm-gitlab-audit", gitlab)
    central_repo = ("unibpm-central-audit", central)
    for repositories in ((gitlab_repo,), (central_repo, gitlab_repo), (gitlab_repo, central_repo)):
        declarations = "".join(
            f"<repository><id>{name}</id><url>{escape(repository.resolve().as_uri())}</url>"
            "<releases><checksumPolicy>fail</checksumPolicy></releases></repository>"
            for name, repository in repositories
        )
        pom.write_text(f'''<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>org.unibpm.verification</groupId>
  <artifactId>mixed-maven-registries</artifactId>
  <version>1</version>
  <repositories>{declarations}</repositories>
  <dependencyManagement><dependencies>{bom}</dependencies></dependencyManagement>
  <dependencies>{webapp}</dependencies>
</project>
''', encoding="utf-8")
        classpath.unlink(missing_ok=True)
        subprocess.run(maven_command(pom, cache) + [
            "validate", "org.apache.maven.plugins:maven-dependency-plugin:3.9.0:build-classpath",
            f"-Dmdep.outputFile={classpath}",
        ], cwd=ROOT, check=True)
        resolved = {Path(file).resolve() for file in classpath.read_text().strip().split(os.pathsep)}
        if (cache / webapp_file).resolve() not in resolved:
            raise ValueError("the mixed Maven consumer did not resolve the primary Webapp JAR")
        for file in (bom_file, webapp_file):
            if sha256_file(cache / file) != sha256_file(central / file):
                raise ValueError(f"the warmed Maven cache contains different bytes for {file}")
    print("PASS: Webapp without a version or classifier resolves with both registries and a warm Maven cache")


def verify_transitive_conflict(repository: Path, work: Path, cache: Path, reports: Path) -> None:
    project = work / CONFLICT_MODE
    project.mkdir()
    pom = project / "pom.xml"
    write_pom(pom, repository, CONFLICT_MODE)
    maven = maven_command(pom, cache)
    tree = project / "dependency-tree.txt"
    subprocess.run(maven + dependency_tree(tree), cwd=ROOT, check=True)
    spring_group, spring_artifact, spring_version = UPSTREAM_SPRING
    original_engine = f"org.camunda.bpm:camunda-engine:jar:{BASE_VERSION}"
    dependencies = tree.read_text(encoding="utf-8")
    if not all(re.search(pattern, dependencies, re.MULTILINE) for pattern in (
        rf"^[+\\]- {re.escape(f'{spring_group}:{spring_artifact}:jar:{spring_version}')}:compile$",
        rf"^[ |]{{3}}[+\\]- {re.escape(original_engine)}:compile$",
        r"^[ |]{6}[+\\]- org\.mybatis:mybatis:jar:[^:]+:compile$",
    )):
        raise ValueError(f"{CONFLICT_MODE} did not resolve the expected transitive engine and MyBatis")

    check = subprocess.run(maven + ["validate"], cwd=ROOT, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
    destination = reports / CONFLICT_MODE
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tree, destination / tree.name)
    (destination / "enforcer.log").write_text(check.stdout, encoding="utf-8")
    # Enforcer stops at the first banned ancestor, so its finding names the engine.
    if check.returncode == 0 or "BannedDependencies failed" not in check.stdout or (
        f"{original_engine} <---" not in check.stdout
    ):
        print(check.stdout, end="")
        raise ValueError(f"{CONFLICT_MODE} did not fail the Enforcer rule for the original engine")
    print(f"PASS: Maven Enforcer rejected transitive {original_engine}")


def runtime_inventory(reports: Path) -> dict:
    components = {}
    for mode in MODES:
        tree = reports / mode / "dependency-tree.txt"
        for line in tree.read_text(encoding="utf-8").splitlines()[1:]:
            if not line.strip():
                continue
            fields = line.lstrip(" |+\\-").split(":")
            if len(fields) not in (5, 6) or any(not field for field in fields):
                raise ValueError(f"{mode} has an unrecognized Maven dependency tree entry")
            group, artifact, kind, *identity = fields
            version, scope = identity[-2:]
            if scope in {"test", "provided", "system"}:
                continue
            if scope not in {"compile", "runtime"}:
                raise ValueError(f"{mode} has an unsupported Maven dependency scope")
            qualifiers = {}
            if len(identity) == 3:
                qualifiers["classifier"] = identity[0]
            if kind != "jar":
                qualifiers["type"] = kind
            purl = f"pkg:maven/{quote(group)}/{quote(artifact)}@{quote(version)}"
            if qualifiers:
                purl += "?" + urlencode(qualifiers)
            components[purl] = {
                "type": "library", "group": group, "name": artifact, "version": version,
                "purl": purl, "bom-ref": purl,
            }
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {"component": {
            "type": "application", "name": "UniBPM public Maven consumer inventory", "version": FORK_VERSION,
        }},
        "components": [components[key] for key in sorted(components)],
        "dependencies": [],
    }


def verify(repository: Path, work: Path, reports: Path) -> None:
    repository = repository.resolve()
    cache = work / "maven-cache"
    for mode in (*MODES, EXTENSION_MODE):
        project = work / mode
        tests = project / "src/test/java/org/unibpm/verification"
        tests.mkdir(parents=True)
        if mode == "embedded":
            shutil.copyfile(FIXTURES / "EmbeddedEngineSmokeTest.java", tests / "EmbeddedEngineSmokeTest.java")
            resources = project / "src/test/resources"
            resources.mkdir()
            shutil.copyfile(DMN_FIXTURE, resources / DMN_FIXTURE.name)
            smoke = "EmbeddedEngineSmokeTest"
        elif mode == EXTENSION_MODE:
            smoke = "EmbeddedExtensionsSmokeTest"
            shutil.copyfile(FIXTURES / f"{smoke}.java", tests / f"{smoke}.java")
        else:
            shutil.copyfile(BOOT_TESTS / "BootRuntimeSmokeTest.java", tests / "BootRuntimeSmokeTest.java")
            for source in KEYCLOAK_TESTS.glob("*.java"):
                shutil.copyfile(source, tests / source.name)
            smoke = "BootRuntimeSmokeTest"
        pom = project / "pom.xml"
        write_pom(pom, repository, mode)
        tree = project / "dependency-tree.txt"
        subprocess.run(maven_command(pom, cache) + dependency_tree(tree) + ["test"], cwd=ROOT, check=True)
        verify_resolution(tree.read_text(encoding="utf-8"), cache, repository, mode)
        results = project / "target/surefire-reports"
        result = ElementTree.parse(results / f"TEST-org.unibpm.verification.{smoke}.xml").getroot()
        if int(result.get("tests", "0")) <= int(result.get("skipped", "0")):
            raise ValueError(f"{mode} did not execute its runtime smoke test")
        destination = reports / mode
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tree, destination / tree.name)
        for report in results.glob("TEST-*.xml"):
            shutil.copyfile(report, destination / report.name)
    verify_transitive_conflict(repository, work, cache, reports)
