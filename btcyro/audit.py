"""Operator tools for signing and verifying actual files, separate from the demo."""
import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path
from time import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from .integrity import Manifest, sign, verify


def record(manifest):
    return {**asdict(manifest), "signature": manifest.signature.hex()}


def from_record(obj):
    return Manifest(**{**obj, "signature": bytes.fromhex(obj["signature"])})


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path, contents, mode=0o644):
    # Exclusive create prevents accidental overwrite; signing keys are owner-only.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as stream:
        stream.write(contents)


def write_json(path, obj):
    write_new(path, (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="cmd", required=True)
    keygen = commands.add_parser("keygen")
    keygen.add_argument("private_key", type=Path)
    keygen.add_argument("public_key", type=Path)
    publish = commands.add_parser("publish")
    publish.add_argument("file", type=Path)
    publish.add_argument("private_key", type=Path)
    publish.add_argument("manifest", type=Path)
    publish.add_argument("checkpoint", type=Path, help="New history snapshot; publish through a trusted separate channel")
    publish.add_argument("--dataset", required=True)
    publish.add_argument("--previous-history", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("file", type=Path)
    check.add_argument("public_key", type=Path)
    check.add_argument("manifest", type=Path)
    check.add_argument("--dataset", required=True)
    check.add_argument("--minimum-version", type=int)
    check.add_argument("--trusted-checkpoint", type=Path)
    check.add_argument("--max-age-seconds", type=int, default=86400)
    args = cli.parse_args()
    try:
        if args.cmd == "keygen":
            if args.private_key.exists() or args.public_key.exists() or args.private_key == args.public_key:
                raise ValueError("Choose two different, unused key paths.")
            key = Ed25519PrivateKey.generate()
            write_new(args.private_key, key.private_bytes_raw(), 0o600)
            write_new(args.public_key, key.public_key().public_bytes_raw())
        elif args.cmd == "publish":
            if args.manifest.exists() or args.checkpoint.exists() or args.manifest == args.checkpoint:
                raise ValueError("Choose two different, unused output paths.")
            key = Ed25519PrivateKey.from_private_bytes(args.private_key.read_bytes())
            original = args.file.read_bytes()
            history = [] if args.previous_history is None else list(map(from_record, read(args.previous_history)))
            now = int(time())
            latest = history[-1] if history else None
            # validate full prior chain before signing its next link
            if latest:
                from .integrity import history_valid
                if not history_valid(history, key.public_key(), args.dataset) or latest.issued_at > now:
                    raise ValueError("Previous history has invalid linkage, scope, signature, or timestamps.")
            m = sign(original, key, args.dataset, len(history) + 1, now,
                     latest.identifier() if latest else None)
            write_json(args.manifest, record(m))
            write_json(args.checkpoint, [*map(record, history), record(m)])
            print(f"Signed {args.dataset} version {m.version}")
        else:
            if args.minimum_version is None and args.trusted_checkpoint is None:
                raise ValueError("Provide an independently trusted checkpoint or minimum version.")
            if args.max_age_seconds < 0 or (args.minimum_version is not None and args.minimum_version < 1):
                raise ValueError("Maximum age cannot be negative; minimum version must be positive.")
            key = Ed25519PublicKey.from_public_bytes(args.public_key.read_bytes())
            m = from_record(read(args.manifest))
            history = (None if args.trusted_checkpoint is None else
                       list(map(from_record, read(args.trusted_checkpoint))))
            result = verify(args.file.read_bytes(), m, key, dataset=args.dataset, now=int(time()),
                            max_age=args.max_age_seconds, minimum_version=args.minimum_version,
                            independent_history=history)
            print(result)
            return 0 if result == "accepted" else 1
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        cli.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
