#!/usr/bin/env python3
"""Exercise the packaged Run distribution, without Maven or a published fork."""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import http.client
import http.cookiejar
import io
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import tarfile
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[2]
REST_AUTH_WARNING = "UniBPM Engine Run REST API authentication is disabled"
BPMN = '''<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"
 xmlns:camunda="http://camunda.org/schema/1.0/bpmn" targetNamespace="run-smoke">
 <process id="runSmoke" isExecutable="true" camunda:historyTimeToLive="1">
  <startEvent id="start"/><sequenceFlow id="a" sourceRef="start" targetRef="script"/>
  <scriptTask id="script" scriptFormat="javascript"><script><![CDATA[
    var items = new (Java.type('java.util.ArrayList'))();
    items.add('graaljs-ok');
    execution.setVariable('javascriptResult', items.get(0));
    var connectors = Java.type('org.camunda.connect.Connectors');
    execution.setVariable('httpConnector', connectors.http().getId());
    execution.setVariable('soapConnector', connectors.soap().getId());
  ]]></script></scriptTask>
  <sequenceFlow id="fromScript" sourceRef="script" targetRef="work"/>
  <userTask id="work" name="Run smoke task" camunda:assignee="demo"/>
  <sequenceFlow id="b" sourceRef="work" targetRef="end"/><endEvent id="end"/>
 </process>
</definitions>'''


class Client:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))

    def request(self, path, data=None, *, form=False, basic=False, expected=200, timeout=10):
        headers = {}
        if data is not None:
            headers["Content-Type"] = ("application/x-www-form-urlencoded" if form
                                       else "application/json")
            data = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
        if basic:
            headers["Authorization"] = "Basic " + base64.b64encode(b"demo:demo").decode()
        for cookie in self.cookies:
            if cookie.name == "XSRF-TOKEN":
                headers["X-XSRF-TOKEN"] = cookie.value
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            response = self.opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read().decode()
            if response.code != expected:
                raise AssertionError(f"{path}: expected HTTP {expected}, got {response.code}: {body[:800]}")
            if "json" in response.headers.get("Content-Type", "") and body:
                return json.loads(body)
            return body


class PackagedRunTest(unittest.TestCase):
    boot_major: str
    core_jar: str
    archive: Path
    reports: Path

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="camunda-run-smoke-")
        cls.addClassCleanup(cls.temp.cleanup)
        # Spaces also exercise quoting in the distribution's start/stop scripts.
        cls.home = Path(cls.temp.name) / "run with spaces"
        cls.home.mkdir()
        with zipfile.ZipFile(cls.archive) as archive:
            archive.extractall(cls.home)
            for item in archive.infolist():
                if item.filename.endswith(".sh"):
                    (cls.home / item.filename).chmod(0o755)
        (cls.home / "configuration/resources/smoke.bpmn").write_text(BPMN)
        cls.reports.mkdir(parents=True, exist_ok=True)

    @contextlib.contextmanager
    def running(self, label, flags, **settings):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        environment = {key: value for key, value in os.environ.items()
                       if key in ("JAVA_HOME", "PATH", "HOME", "TMPDIR", "LANG")}
        environment.update(SERVER_ADDRESS="127.0.0.1", SERVER_PORT=str(port), **settings)
        log_path = self.reports / f"{label}.log"
        with log_path.open("w") as log:
            process = subprocess.Popen(["./start.sh", *flags], cwd=self.home, env=environment,
                                       stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                client = Client(port)
                deadline = time.monotonic() + 120
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"Run exited ({process.returncode}); see {log_path}")
                    # Wait for full context initialization, including auto-deployment.
                    if "Started CamundaBpmRun" in log_path.read_text(errors="replace"):
                        break
                    time.sleep(0.3)
                else:
                    self.fail(f"Run startup timed out; see {log_path}")
                yield client
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=25)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=10)

    def test_archive_layout_and_stack(self):
        for name in ("start.sh", "start.bat", "shutdown.sh", "shutdown.bat", "BUILDING.md",
                     "configuration/default.yml", "configuration/production.yml",
                     f"internal/{self.core_jar}"):
            self.assertTrue((self.home / name).is_file(), name)
        with zipfile.ZipFile(self.archive) as zipped, tarfile.open(self.archive.with_suffix(".tar.gz")) as tar:
            zip_files = {item.filename for item in zipped.infolist() if not item.is_dir()}
            tar_files = {item.name for item in tar.getmembers() if item.isfile()}
            self.assertEqual(zip_files, tar_files)
            self.assertTrue(tar.getmember("start.sh").mode & 0o111)
            self.assertTrue(zipped.getinfo("start.sh").external_attr >> 16 & 0o111)
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                with zipped.open(member.name) as zip_entry, tar.extractfile(member) as tar_entry:
                    self.assertEqual(hashlib.file_digest(zip_entry, "sha256").digest(),
                                     hashlib.file_digest(tar_entry, "sha256").digest(), member.name)
        jars = sorted(self.home.rglob("*.jar"))
        names = [p.name for p in jars]
        with zipfile.ZipFile(self.home / f"internal/{self.core_jar}") as core:
            core_names = [Path(n).name for n in core.namelist()
                          if n.startswith("BOOT-INF/lib/") and n.endswith(".jar")]
            mybatis = [entry for entry in core.namelist()
                       if entry.startswith("BOOT-INF/lib/camunda-mybatis-") and entry.endswith(".jar")]
            self.assertEqual(1, len(mybatis), "Expected one patched MyBatis JAR")
            with zipfile.ZipFile(io.BytesIO(core.read(mybatis[0]))) as runtime:
                ognl = runtime.read("META-INF/maven/ognl/ognl/pom.properties")
                self.assertIn(b"version=3.4.16", ognl.splitlines())
            if self.boot_major == "3":
                spin_all, = [entry for entry in core.namelist()
                             if entry.startswith("BOOT-INF/lib/camunda-spin-dataformat-all-")
                             and entry.endswith(".jar")]
                with zipfile.ZipFile(io.BytesIO(core.read(spin_all))) as spin:
                    for artifact in ("jackson-core", "jackson-databind"):
                        metadata = spin.read(
                            f"META-INF/maven/com.fasterxml.jackson.core/{artifact}/pom.properties"
                        )
                        self.assertIn(b"version=2.21.8", metadata.splitlines())
        self.assertFalse(any(name.startswith("mybatis-") for name in names + core_names))
        self.assertEqual([], sorted(set(names) & set(core_names)), "Duplicate core libraries")
        self.assertEqual(len(names), len(set(names)), "Libraries duplicated across optional modules")
        names += core_names
        expected = {
            "3": ("3.5.16", "6.2.19", "10.1.60"),
            "4": ("4.1.3", "7.0.11", "11.0.29"),
        }[self.boot_major]
        for artifact, version in zip(("spring-boot", "spring-core", "tomcat-embed-core"), expected):
            self.assertIn(f"{artifact}-{version}.jar", names)
        if self.boot_major == "4":
            self.assertIn(f"spring-boot-starter-security-oauth2-client-{expected[0]}.jar", names)
            self.assertNotIn(f"spring-boot-starter-oauth2-client-{expected[0]}.jar", names)
            self.assertEqual(["js-scriptengine-25.0.5.1.jar"],
                             sorted(name for name in names if name.startswith("js-scriptengine-")))
            self.assertIn("js-language-25.0.5.1.jar", names)
        else:
            self.assertIn(f"spring-boot-starter-oauth2-client-{expected[0]}.jar", names)
        for library in ("jackson-core-2.21.8", "jackson-databind-2.21.8",
                        "commons-lang3-3.20.0", "log4j-api-2.25.5", "log4j-to-slf4j-2.25.5"):
            self.assertIn(f"{library}.jar", names)
        # Check all Boot, Framework and embedded Tomcat JARs against the selected stack.
        for name in names:
            match = re.match(
                r"(spring-boot(?:-[a-z0-9-]+)?|spring-(?:aop|aspects|beans|context(?:-support)?|"
                r"core|expression|instrument|jcl|jdbc|jms|messaging|orm|oxm|test|tx|"
                r"web(?:flux|mvc|socket)?)|tomcat-[a-z-]+)-([0-9][^.]*\.[^/]+)\.jar$", name)
            if match:
                artifact, version = match.groups()
                index = 0 if artifact.startswith("spring-boot") else 2 if artifact.startswith("tomcat-") else 1
                self.assertEqual(expected[index], version, f"Unexpected stack dependency: {name}")
        (self.reports / "packaged-jars.txt").write_text("\n".join(sorted(names)) + "\n")
        with (self.reports / "archive.sha256").open("w") as checksums:
            for archive in (self.archive, self.archive.with_suffix(".tar.gz")):
                with archive.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                checksums.write(f"{digest}  {archive.name}\n")

    def test_rejects_unsupported_java_before_application_start(self):
        # Simulate the first incompatible JVM at the executable boundary to
        # exercise the actual packaged scripts, including their version parsing.
        version, requirement = (22, "JDK 17 or JDK 21") if self.boot_major == "3" else (28, "JDK 17 through 27")
        fake_java = Path(self.temp.name) / "unsupported java"
        fake_java.write_text(f'''#!/bin/bash
if [[ "$*" == *-version* ]]; then
  echo 'openjdk version "{version}.0.1"' >&2
  echo '    java.specification.version = {version}' >&2
  exit 0
fi
touch unexpected-jvm-start
exit 93
''')
        fake_java.chmod(0o755)
        result = subprocess.run(["./start.sh", "--webapps", "--rest", "--example"],
                                cwd=self.home, env=dict(os.environ, JAVA=str(fake_java)),
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(1, result.returncode, result.stdout + result.stderr)
        self.assertIn(requirement, result.stderr)
        self.assertFalse((self.home / "unexpected-jvm-start").exists())

    def test_process_webapps_and_restart(self):
        version = ET.parse(ROOT / "pom.xml").getroot().findtext("{http://maven.apache.org/POM/4.0.0}version")
        with self.running("webapps-rest", ["--webapps", "--rest"]) as client:
            self.assertEqual([{"name": "default"}], client.request("/engine-rest/engine"))
            for app in ("cockpit", "tasklist", "admin", "welcome"):
                page = client.request(f"/camunda/app/{app}/default/")
                self.assertIn(f"<title>UniBPM Engine {app.capitalize()}</title>", page)
                self.assertIn(f'version="v{version}"', page)
                self.assertIn(f"?bust={version}", page)
            welcome = client.request("/camunda-welcome/index.html")
            self.assertIn("<title>Welcome to UniBPM Engine</title>", welcome)
            self.assertNotIn("migrate to Camunda 8", welcome)
            client.request("/camunda/api/admin/auth/user/default/login/cockpit",
                           {"username": "demo", "password": "demo"}, form=True)
            users = client.request("/camunda/api/engine/engine/default/user")
            self.assertTrue(any(user["id"] == "demo" for user in users))
            started = client.request("/engine-rest/process-definition/key/runSmoke/start", {
                "variables": {"payload": {"type": "Json", "value": '{"ok":true}'},
                              "document": {"type": "Xml", "value": "<ok/>"}}}, timeout=60)
            instance = started["id"]
            tasks = client.request(f"/engine-rest/task?processInstanceId={instance}")
            self.assertEqual("Run smoke task", tasks[0]["name"])
            task_id = tasks[0]["id"]
        self.assertIn(REST_AUTH_WARNING, (self.reports / "webapps-rest.log").read_text())
        with self.running("restart-auth", ["--webapps", "--rest"],
                          CAMUNDA_BPM_RUN_AUTH_ENABLED="true") as client:
            client.request("/engine-rest/task", expected=401)
            client.request(f"/engine-rest/task/{task_id}", basic=True)
            variables = client.request(f"/engine-rest/process-instance/{instance}/variables?deserializeValues=false", basic=True)
            self.assertEqual({"ok": True}, json.loads(variables["payload"]["value"]))
            self.assertEqual("Xml", variables["document"]["type"])
            self.assertEqual("ok", ET.fromstring(variables["document"]["value"]).tag)
            self.assertEqual("graaljs-ok", variables["javascriptResult"]["value"])
            self.assertEqual("http-connector", variables["httpConnector"]["value"])
            self.assertEqual("soap-http-connector", variables["soapConnector"]["value"])
            client.request(f"/engine-rest/task/{task_id}/complete", {}, basic=True, expected=204)
            history = client.request(f"/engine-rest/history/process-instance/{instance}", basic=True)
            self.assertEqual("COMPLETED", history["state"])
        self.assertNotIn(REST_AUTH_WARNING, (self.reports / "restart-auth.log").read_text())

    def test_rest_only_and_oauth2_without_registration(self):
        with self.running("rest-oauth2", ["--rest", "--oauth2"]) as client:
            self.assertEqual([{"name": "default"}], client.request("/engine-rest/engine"))
            client.request("/camunda/app/cockpit/default/", expected=404)

    def test_oauth2_registration_redirect(self):
        prefix = "spring.security.oauth2.client."
        properties = {
            prefix + "registration.smoke.client-id": "smoke-client",
            prefix + "registration.smoke.client-secret": "smoke-secret",
            prefix + "registration.smoke.authorization-grant-type": "authorization_code",
            prefix + "registration.smoke.redirect-uri": "{baseUrl}/login/oauth2/code/{registrationId}",
            prefix + "registration.smoke.scope": "openid",
            prefix + "provider.smoke.authorization-uri": "http://127.0.0.1:1/authorize",
            prefix + "provider.smoke.token-uri": "http://127.0.0.1:1/token",
            prefix + "provider.smoke.jwk-set-uri": "http://127.0.0.1:1/jwks",
        }
        with self.running("oauth2-configured", ["--webapps", "--rest", "--oauth2"],
                          SPRING_APPLICATION_JSON=json.dumps(properties)) as client:
            # Webapp OAuth2 does not enable the separate Run REST authentication filter.
            self.assertEqual([{"name": "default"}], client.request("/engine-rest/engine"))
            # Observe the login redirect without connecting to an identity provider.
            connection = http.client.HTTPConnection(urllib.parse.urlparse(client.base).netloc, timeout=10)
            try:
                connection.request("GET", "/camunda/app/cockpit/default/")
                response = connection.getresponse()
                self.assertEqual(302, response.status)
                # Tomcat may convert Spring Security's relative redirect to an absolute URL.
                self.assertEqual(client.base + "/oauth2/authorization/smoke",
                                 urllib.parse.urljoin(client.base, response.getheader("Location")))
                response.read()
            finally:
                connection.close()
        self.assertIn(REST_AUTH_WARNING, (self.reports / "oauth2-configured.log").read_text())

    def test_webapps_only_and_invoice(self):
        with self.running("webapps-example", ["--webapps", "--example"]) as client:
            self.assertIn("<html", client.request("/camunda/app/cockpit/default/").lower())
            invoice = client.request("/camunda-invoice/index.html")
            self.assertIn("<title>UniBPM Engine Invoice Example</title>", invoice)
            client.request("/engine-rest/engine", expected=404)
            client.request("/camunda/api/admin/auth/user/default/login/cockpit",
                           {"username": "demo", "password": "demo"}, form=True)
            definitions = client.request("/camunda/api/engine/engine/default/process-definition?key=invoice")
            self.assertTrue(definitions, "Invoice was not deployed")
        self.assertNotIn(REST_AUTH_WARNING, (self.reports / "webapps-example.log").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boot", choices=("3", "4"), default="4")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--reports", type=Path)
    args = parser.parse_args()
    run_directory = "run" if args.boot == "3" else "run-4"
    artifact_id = "camunda-bpm-run" if args.boot == "3" else "unibpm-engine-run-boot4"
    args.reports = args.reports or ROOT / "build/reports/camunda-run" / f"boot-{args.boot}"
    archives = sorted((ROOT / "distro" / run_directory / "distro/target").glob(f"{artifact_id}-*.zip"))
    if args.archive is None and len(archives) != 1:
        parser.error("build one Run ZIP first, or specify --archive")
    PackagedRunTest.boot_major = args.boot
    PackagedRunTest.core_jar = f"{artifact_id}-core.jar"
    PackagedRunTest.archive = (args.archive or archives[0]).resolve()
    PackagedRunTest.reports = args.reports.resolve()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PackagedRunTest)
    started = time.monotonic()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = ET.Element("testsuite", name=f"packaged-camunda-run-boot-{args.boot}", tests=str(result.testsRun),
                        failures=str(len(result.failures)), errors=str(len(result.errors)),
                        time=str(round(time.monotonic() - started, 3)))
    failed = {test.id(): (kind, detail) for kind, entries in
              (("failure", result.failures), ("error", result.errors)) for test, detail in entries}
    for name in unittest.defaultTestLoader.getTestCaseNames(PackagedRunTest):
        case = ET.SubElement(report, "testcase", classname=f"PackagedRunBoot{args.boot}Test", name=name)
        key = PackagedRunTest(name).id()
        if key in failed:
            kind, detail = failed[key]
            ET.SubElement(case, kind).text = detail
    args.reports.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(report).write(args.reports / "junit.xml", encoding="utf-8", xml_declaration=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
