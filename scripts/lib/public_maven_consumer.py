"""Exercise the public embedded engine and both Spring Boot 4 integration paths."""

from html import escape
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from check_maven_repository import sha256_file
from fork_release import FORK_VERSION, ROOT, verify_consumer_tomcat, verify_keycloak_http_components


GROUP = "com.unibpm.engine"
PUBLIC_CACHE_PATH = Path("com/unibpm/engine")
MODES = ("embedded", "boot4-bom", "boot4-parent")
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
    if mode == "embedded":
        bom = "unibpm-engine-bom"
        dependencies.extend((
            dependency(GROUP, "unibpm-engine"),
            dependency("com.h2database", "h2", "<version>2.4.240</version><scope>test</scope>"),
        ))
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
    <plugin><artifactId>maven-compiler-plugin</artifactId><version>3.14.1</version></plugin>
    <plugin><artifactId>maven-surefire-plugin</artifactId><version>3.5.6</version>
      <configuration><failIfNoTests>true</failIfNoTests></configuration>
    </plugin>
  </plugins></build>
</project>
''', encoding="utf-8")


def verify_resolution(tree: str, cache: Path, repository: Path, mode: str) -> None:
    engine = f"{GROUP}:unibpm-engine:jar:{FORK_VERSION}:"
    if tree.count(engine) != 1 or re.search(r"\borg\.camunda\.(?:bpm|commons|spin)[.:]", tree):
        raise ValueError(f"{mode} must resolve one UniBPM engine and no Camunda fork dependencies")
    if "org.mybatis:mybatis:" in tree:
        raise ValueError(f"{mode} resolved upstream MyBatis alongside the fork")
    if mode != "embedded":
        verify_consumer_tomcat(tree, "4")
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
    for mode in MODES:
        project = work / mode
        tests = project / "src/test/java/org/unibpm/verification"
        tests.mkdir(parents=True)
        if mode == "embedded":
            shutil.copyfile(FIXTURES / "EmbeddedEngineSmokeTest.java", tests / "EmbeddedEngineSmokeTest.java")
            resources = project / "src/test/resources"
            resources.mkdir()
            shutil.copyfile(DMN_FIXTURE, resources / DMN_FIXTURE.name)
        else:
            shutil.copyfile(BOOT_TESTS / "BootRuntimeSmokeTest.java", tests / "BootRuntimeSmokeTest.java")
            for source in KEYCLOAK_TESTS.glob("*.java"):
                shutil.copyfile(source, tests / source.name)
        pom = project / "pom.xml"
        write_pom(pom, repository, mode)
        tree = project / "dependency-tree.txt"
        subprocess.run([
            "./mvnw", "-B", "-ntp", "-f", str(pom), f"-Dmaven.repo.local={cache}",
            "org.apache.maven.plugins:maven-dependency-plugin:3.9.0:tree", f"-DoutputFile={tree}", "test",
        ], cwd=ROOT, check=True)
        verify_resolution(tree.read_text(encoding="utf-8"), cache, repository, mode)
        results = project / "target/surefire-reports"
        smoke = "EmbeddedEngineSmokeTest" if mode == "embedded" else "BootRuntimeSmokeTest"
        result = ElementTree.parse(results / f"TEST-org.unibpm.verification.{smoke}.xml").getroot()
        if int(result.get("tests", "0")) <= int(result.get("skipped", "0")):
            raise ValueError(f"{mode} did not execute its runtime smoke test")
        destination = reports / mode
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tree, destination / tree.name)
        for report in results.glob("TEST-*.xml"):
            shutil.copyfile(report, destination / report.name)
