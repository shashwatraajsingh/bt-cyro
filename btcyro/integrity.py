"""Detached signatures and independent checkpoints for published crop data."""
from dataclasses import dataclass
from hashlib import sha256
import json
from time import perf_counter_ns
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

DOMAIN = "bt-cyro/panel-manifest/v1"


def canonical(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode()


def digest(data):
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class Manifest:
    dataset: str
    version: int
    issued_at: int
    previous: str | None
    checksum: str
    signature: bytes

    def message(self):
        return canonical(dict(domain=DOMAIN, dataset=self.dataset, version=self.version,
                              issued_at=self.issued_at, previous=self.previous,
                              sha256=self.checksum))

    def identifier(self):
        return digest(self.message() + self.signature)


def sign(data, key, dataset, version, issued_at, previous=None):
    draft = Manifest(dataset, version, issued_at, previous, digest(data), b"")
    return Manifest(**{**vars(draft), "signature": key.sign(draft.message())})


def signature_ok(manifest, key):
    try:
        key.verify(manifest.signature, manifest.message())
        return True
    except (InvalidSignature, TypeError, ValueError):
        return False


def history_valid(history, key, dataset):
    prev = None
    for expected_version, entry in enumerate(history, 1):
        if (not signature_ok(entry, key) or entry.dataset != dataset or
            entry.version != expected_version or entry.previous != (
                prev.identifier() if prev else None) or
            (prev is not None and entry.issued_at < prev.issued_at)):
            return False
        prev = entry
    return bool(history)


def verify(data, manifest, key, *, dataset, now, max_age, minimum_version=None,
           independent_history=None):
    if not signature_ok(manifest, key):
        return "invalid_signature"
    if manifest.dataset != dataset or manifest.version < 1:
        return "wrong_scope_or_version"
    if manifest.checksum != digest(data):
        return "payload_changed"
    if minimum_version is None and independent_history is None:
        return "accepted"
    if not 0 <= now - manifest.issued_at <= max_age:
        return "outside_freshness_window"
    if minimum_version is not None and manifest.version < minimum_version:
        return "rollback"
    if independent_history is not None:
        if not independent_history:
            return "missing_checkpoint"
        if not history_valid(independent_history, key, dataset):
            return "invalid_history"
        if manifest.identifier() != independent_history[-1].identifier():
            return "not_latest_checkpoint"
    return "accepted"


def demo():
    key = Ed25519PrivateKey.generate()  # Ephemeral, never save a signing key in the repo.
    data_id, now, max_age = "rice-demo", 205, 50
    old_yield = [1900, 2000, 2100]
    truth = [2100, 2200, 2300]
    wrong = [2100, 4500, 2300]
    encode = lambda values: canonical({"yield_kg_ha": values})
    old = sign(encode(old_yield), key, data_id, 1, 190)
    latest = sign(encode(truth), key, data_id, 2, 200, old.identifier())
    signed_wrong = sign(encode(wrong), key, data_id, 2, 200, old.identifier())
    scenarios = [
        ("clean", truth, latest, latest, False),
        ("post_sign_edit", wrong, latest, latest, True),
        ("valid_signed_rollback", old_yield, old, latest, True),
        ("wrong_before_signing", wrong, signed_wrong, signed_wrong, True),
    ]
    results = []
    for strategy in ("signature_only", "signature_freshness_version", "independent_history"):
        observations = []
        for name, supplied, manifest, head, is_bad in scenarios:
            data = encode(supplied)
            extra = ({"minimum_version": 2} if strategy != "signature_only" else {})
            if strategy == "independent_history":
                extra["independent_history"] = (old, head)
            elapsed = []
            for _ in range(7):
                start = perf_counter_ns()
                verdict = verify(data, manifest, key.public_key(), dataset=data_id,
                                 now=now, max_age=max_age, **extra)
                elapsed.append((perf_counter_ns() - start) / 1e6)
            accepted = verdict == "accepted"
            values = supplied if accepted else old_yield  # Explicit last-trusted fallback.
            mae = sum(abs(x-y) for x, y in zip(values, truth)) / len(truth)
            observations.append(dict(case=name, is_bad=is_bad, verdict=verdict, accepted=accepted,
                                     median_verify_ms=sorted(elapsed)[len(elapsed)//2],
                                     coverage=len(truth) if accepted else 0, supplied_rows=len(truth),
                                     fallback_used=not accepted, downstream_mae_kg_ha=mae))
        results.append(dict(strategy=strategy, cases=observations,
                            bad_cases_detected=sum(o["is_bad"] and not o["accepted"] for o in observations),
                            clean_false_rejections=sum(not o["is_bad"] and not o["accepted"] for o in observations),
                            accepted_row_fraction=sum(o["coverage"] for o in observations) /
                            sum(o["supplied_rows"] for o in observations)))
    return {"kind": "synthetic payloads; local verification timings; no distributed governance",
            "results": results}
