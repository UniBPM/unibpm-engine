#!/usr/bin/env python3
"""Build, unpack and run a local Camunda distribution, keeping user data outside target."""

import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def check_java(boot):
    java_home = os.environ.get("JAVA_HOME")
    candidate = os.environ.get("JAVA") or (str(Path(java_home) / "bin/java") if java_home else "java")
    java = str(Path(shutil.which(candidate) or candidate).absolute())
    result = subprocess.run([java, "-XshowSettings:properties", "-version"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
    match = re.search(r"^\s*java.specification.version\s*=\s*(\S+)", result.stdout, re.MULTILINE)
    version = match.group(1) if match else "unknown"
    supported = ("17", "21") if boot == "3" else tuple(map(str, range(17, 28)))
    requirement = "JDK 17 or JDK 21" if boot == "3" else "JDK 17 through 27"
    if result.returncode != 0 or version not in supported:
        raise RuntimeError(
            f"Run on Boot {boot} requires {requirement}; selected Java {version}: {java}. "
            "Set JAVA_HOME to a supported JDK and remove any conflicting JAVA override. "
            "On macOS: JAVA_HOME=$(/usr/libexec/java_home -v 17) ./start.sh")
    # Use the same executable after switching to the runtime working directory.
    os.environ["JAVA"] = java
    print(f"Using JDK {version}: {java}", flush=True)


def update_defaults(configuration, previous, incoming):
    # Update only files still identical to the previous distribution. This also
    # removes superseded bundled JDBC/Groovy JARs without touching custom libraries.
    for old in previous.rglob("*"):
        if not old.is_file():
            continue
        relative = old.relative_to(previous)
        local = configuration / relative
        replacement = incoming / relative
        if local.is_file() and not local.is_symlink() and local.read_bytes() == old.read_bytes():
            if replacement.is_file():
                shutil.copy2(replacement, local)
            else:
                local.unlink()
    for new in incoming.rglob("*"):
        relative = new.relative_to(incoming)
        local = configuration / relative
        if new.is_dir():
            local.mkdir(parents=True, exist_ok=True)
        elif not local.exists() and not (previous / relative).exists():
            shutil.copy2(new, local)


def prepare(archive, home):
    with archive.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    fingerprint = digest.hexdigest()
    marker = home / ".archive-sha256"
    if marker.is_file() and marker.read_text() == fingerprint:
        return

    # Unpack completely before replacing binaries. Local configuration changes and
    # H2 data live beside internal/ and survive a rebuild.
    with tempfile.TemporaryDirectory(prefix=".unpack-", dir=home) as directory:
        staging = Path(directory)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(staging)
        for required in ("start.sh", "internal/run.sh", "configuration/default.yml"):
            if not (staging / required).is_file():
                raise RuntimeError(f"Incomplete Run archive: missing {required}")
        for script in staging.rglob("*.sh"):
            script.chmod(0o755)
        configuration = home / "configuration"
        defaults = home / "distribution-defaults"
        if not configuration.exists():
            shutil.copytree(staging / "configuration", configuration)
        else:
            update_defaults(configuration, defaults, staging / "configuration")
        # Keep the new defaults available for comparison with local settings.
        if defaults.exists():
            shutil.rmtree(defaults)
        shutil.move(str(staging / "configuration"), defaults)
        internal = home / "internal"
        if internal.exists():
            shutil.rmtree(internal)
        shutil.move(str(staging / "internal"), internal)
        for item in staging.iterdir():
            if item.is_file():
                shutil.copy2(item, home / item.name)
        marker.write_text(fingerprint)


def serve(home):
    print(f"Run directory: {home}", flush=True)
    print("Once startup completes, open http://localhost:"
          f"{os.environ.get('SERVER_PORT', '8080')}/camunda/", flush=True)
    print("Local login: demo / demo. Stop: Ctrl+C.", flush=True)
    process = None
    pending_signals = []

    def forward(signum, _frame):
        if process is None:
            pending_signals.append(signum)
        elif process.poll() is None:
            try:
                os.killpg(process.pid, signum)
            except ProcessLookupError:
                pass

    # Install before spawning: a CI/background parent can leave SIGINT ignored.
    # Ignored signals survive exec; caught signals reset to their default action.
    handlers = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            handlers[sig] = signal.signal(sig, forward)
        with subprocess.Popen([str(home / "start.sh"), "--webapps", "--rest", "--example"],
                              cwd=home, start_new_session=True) as process:
            for sig in pending_signals:
                forward(sig, None)
            result = process.wait()
            return result if result >= 0 else 128 - result
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


def main():
    parser = argparse.ArgumentParser(
        prog="./start.sh",
        description="Build and start local UniBPM Engine Run (Webapps, REST and Invoice).",
        epilog="Example: ./start.sh --boot 3 --rebuild -- -s /path/to/settings.xml")
    parser.add_argument("--boot", choices=("3", "4"), default="4", help="Spring Boot major (default: 4)")
    parser.add_argument("--rebuild", action="store_true", help="rebuild from current sources; keep local data/settings")
    parser.add_argument("maven_options", nargs=argparse.REMAINDER, help="build options after --")
    args = parser.parse_args()
    maven_options = args.maven_options
    if maven_options[:1] == ["--"]:
        maven_options = maven_options[1:]
    if maven_options and not args.rebuild:
        parser.error("Maven options require --rebuild")

    # Cached distributions bypass Maven's toolchain check, so validate every start.
    check_java(args.boot)
    version = ET.parse(ROOT / "pom.xml").getroot().findtext("{http://maven.apache.org/POM/4.0.0}version")
    run_module = "run" if args.boot == "3" else "run-4"
    artifact = "camunda-bpm-run" if args.boot == "3" else "unibpm-engine-run-boot4"
    archive = ROOT / f"distro/{run_module}/distro/target/{artifact}-{version}.zip"
    home = ROOT / ".camunda-run" / f"boot-{args.boot}" / version
    home.mkdir(parents=True, exist_ok=True)
    with (home / ".launcher.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"Run is already starting or running in {home}; stop it first") from None
        if args.rebuild or not archive.is_file():
            # Both Boot variants build shared reactor modules in this checkout.
            with (ROOT / ".camunda-run/.build.lock").open("a") as build_lock:
                try:
                    fcntl.flock(build_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise RuntimeError("Another Run launcher is building this checkout; retry when it finishes") from None
                print(f"Building UniBPM Engine Run on Boot {args.boot}; first build downloads dependencies.", flush=True)
                subprocess.run([str(ROOT / "scripts/build-camunda-run.sh"), "--boot", args.boot,
                                "-DskipTests", *maven_options], cwd=ROOT, check=True)
        prepare(archive, home)
        return serve(home)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, RuntimeError, zipfile.BadZipFile) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
