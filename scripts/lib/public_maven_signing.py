"""Write and verify a detached OpenPGP signature for a Maven release file."""

from pathlib import Path
import subprocess


def sign_artifact(file: Path, key: str, passphrase: str | None = None, *, env=None) -> None:
    signature = Path(f"{file}.asc")
    command = ["gpg", "--batch", "--local-user", key, "--armor"]
    if passphrase is not None:
        command.extend(["--pinentry-mode", "loopback", "--passphrase-fd", "0"])
    command.extend(["--output", str(signature), "--detach-sign", str(file)])
    subprocess.run(command, input=None if passphrase is None else passphrase + "\n",
                   text=True, env=env, check=True)
    subprocess.run(["gpg", "--batch", "--verify", str(signature), str(file)], env=env, check=True)
