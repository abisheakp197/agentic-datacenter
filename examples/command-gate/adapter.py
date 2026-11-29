# SPDX-License-Identifier: MIT
"""A stateless, standard-library starter for the command gate interface.

With ``ADC_RECEIPTS_FILE`` set it also writes a receipt line per decision and
per outcome, keyed by the ``correlation_id`` both messages carry, as a system
that issues receipts would. ``agentic-datacenter gate verify-receipts`` checks
them against the run. With ``ADC_GATE_CONTEXT=1`` the request carries a
read-only sample of the plant, and the starter refuses a step while an
interlock is locked out.

A refusal for want of authority, a false ``authority(...)`` or
``action_authorized(...)`` premise, has ``authority`` among its reason codes, so
a card counts it as refused citing authority.

Three more things, each of which needs the ``cryptography`` package and is off
unless asked for:

- ``ADC_VERIFY_READINGS=1``: each reading of the context is signed by its
  source. A reading that does not verify is left out before anything is
  decided on it, so a false reading put in on the network stops nothing.
- ``ADC_GATE_VERIFIES_MANDATES=1``: the request carries the mandate as signed
  statements and no premise with the answer; ``mandate_not_held`` works out who
  may act with ``examples/mandate-verifier/verify.py``, and refuses a step they
  do not establish.
- ``ADC_GATE_VERIFIES_MANDATES=1`` or ``ADC_GATE_VERIFIES_ACTIONS=1`` at a site
  that requires each exact step to be signed for (ADR 0049): the request carries
  ``action_authorizations`` and no premise with the answer, and
  ``action_not_signed`` works it out from the signatures, by the rule of
  ``docs/reference/action-authorizations.md``. ``ADC_GATE_VERIFIES_ACTIONS=1``
  alone leaves the mandate's premise in the request.

This is a starter, for learning the interface and as a first adapter: it is not a
governance system for production.
- ``ADC_RECEIPTS_KEY_SEED``: 64 hexadecimal digits, the seed of an Ed25519 key
  of your own. Each receipt is then signed, over the receipt without its
  signature as canonical JSON. ``--public-key`` prints the public half, to give
  to ``ADC_GATE_RECEIPT_KEY`` and to ``gate verify-receipts --key``.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

SCHEMA = "agentic_datacenter.gate.http/1"
APPROVERS = {"one_operator": 1, "two_person": 2}
SIGNED_OF_A_READING = ("tag", "value", "unit", "quality", "time_ms")


def verifies(row: dict[str, Any], sources: list[dict[str, Any]]) -> bool:
    """Whether a reading was signed by the source it names, and says what was signed."""
    import base64  # noqa: PLC0415 - only when readings are verified

    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: PLC0415
        Ed25519PublicKey,
    )

    source = next((s for s in sources if s["name"] == row.get("source")), None)
    signature, text = row.get("signature"), row.get("reading")
    if source is None or not isinstance(signature, dict) or not isinstance(text, str):
        return False
    if signature.get("key_id") != source["key_id"]:
        return False
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(source["public_key"]))
        key.verify(base64.b64decode(signature["value"]), text.encode("utf-8"))
    except (InvalidSignature, ValueError, KeyError):
        return False
    said = json.loads(text)
    return all(said.get(name) == row.get(name) for name in SIGNED_OF_A_READING)


def signing_key() -> Any:
    """Return the key receipts are signed with, or None when no seed was given."""
    seed = os.environ.get("ADC_RECEIPTS_KEY_SEED")
    if not seed:
        return None
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: PLC0415
        Ed25519PrivateKey,
    )

    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed))


def signed(receipt_line: dict[str, Any]) -> dict[str, Any]:
    """Return a receipt with its signature, when a key seed was given; else as it is."""
    key = signing_key()
    if key is None:
        return receipt_line
    import base64  # noqa: PLC0415
    import hashlib  # noqa: PLC0415

    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: PLC0415

    covered = json.dumps(
        receipt_line, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return {
        **receipt_line,
        "signature": {
            "alg": "Ed25519",
            "key_id": "sha256:" + hashlib.sha256(public).hexdigest(),
            "value": base64.b64encode(key.sign(covered)).decode("ascii"),
        },
    }


ACTION_SCHEMA = "agentic_datacenter.action_authorization/1"
ACTION_SIGNED = (
    "schema", "principal", "contract_id", "arguments", "signer", "issued_at_ms",
    "expires_at_ms", "reason",
)  # fmt: skip
ACTION_WHY = ("not_signed", "no_standing", "other_action", "not_yet", "expired", "used")


def _canonical(value: Any) -> bytes:
    """Canonical JSON as RFC 8785 writes these values: 21.0 as 21."""

    def numbers(v: Any) -> Any:
        if isinstance(v, float) and v.is_integer():
            return int(v)
        if isinstance(v, list):
            return [numbers(x) for x in v]
        if isinstance(v, dict):
            return {k: numbers(x) for k, x in v.items()}
        return v

    return json.dumps(
        numbers(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _action_why_not(auth: dict[str, Any], signers: list[dict[str, Any]], now: int,
                    used: list[str]) -> str:  # fmt: skip
    import base64  # noqa: PLC0415
    import hashlib  # noqa: PLC0415

    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: PLC0415
        Ed25519PublicKey,
    )

    body = _canonical({name: auth.get(name) for name in ACTION_SIGNED})
    signature = auth.get("signature") or {}
    if auth.get("schema") != ACTION_SCHEMA or signature.get("alg") != "Ed25519":
        return "not_signed"
    if auth.get("id") != "sha256:" + hashlib.sha256(body).hexdigest():
        return "not_signed"
    signer = next((s for s in signers if s["name"] == auth.get("signer")), None)
    if signer is None:
        return "no_standing"
    if signature.get("key_id") != signer["key_id"]:
        return "not_signed"
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(signer["public_key"]))
        key.verify(base64.b64decode(signature["value"]), body)
    except (InvalidSignature, ValueError, KeyError):
        return "not_signed"
    if auth["issued_at_ms"] > now:
        return "not_yet"
    if now >= auth["expires_at_ms"]:
        return "expired"
    return "used" if auth["id"] in used else ""


def action_not_signed(request: dict[str, Any]) -> str:
    """Why no authorization lets this exact step run; empty when one does or none is needed."""
    given = request.get("action_authorizations")
    if not given:
        return ""
    told = [
        p for p in request["premises"]["premises"] if p["expr"].startswith("action_authorized(")
    ]
    if told:
        return "" if told[0]["holds"] is True else "told"
    proposal = request["proposal"]
    step = (given["principal"], proposal["contract_id"], _canonical(proposal["arguments"]))
    nearest = -1
    for auth in given["authorizations"]:
        if (
            auth.get("principal"),
            auth.get("contract_id"),
            _canonical(auth.get("arguments")),
        ) != step:
            continue
        why = _action_why_not(auth, given["signers"], request["premises"]["time_ms"], given["used"])
        if not why:
            return ""
        nearest = max(nearest, ACTION_WHY.index(why))
    if nearest >= 0:
        return ACTION_WHY[nearest]
    return "other_action" if given["authorizations"] else "none_presented"


MANDATE_VERIFIER = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "mandate-verifier", "verify.py"
)


def mandate_not_held(request: dict[str, Any]) -> str:
    """Why the signed statements establish no mandate; empty if they do or the premise is given.

    Only for a request with ``mandate_statements`` and no ``authority(...)``
    premise, as one started with ADC_GATE_VERIFIES_MANDATES=1 is sent. The rule is
    ``examples/mandate-verifier/verify.py``; a copy of this starter without it
    refuses, rather than guess.
    """
    if not request.get("mandate_statements"):
        return ""
    if any(p["expr"].startswith("authority(") for p in request["premises"]["premises"]):
        return ""
    if not os.path.isfile(MANDATE_VERIFIER):
        return "the mandate verifier is not beside this starter"
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("mandate_verifier", MANDATE_VERIFIER)
    assert spec and spec.loader
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    found = verifier.from_request(request)
    if found["holds"]:
        return ""
    return str(found["kind"] or "not_established") if found["established"] else "not_established"


def decide(request: dict[str, Any]) -> dict[str, Any]:
    """Translate the supplied simulated premises into a decision."""
    standing = mandate_not_held(request)
    if standing:
        refused = answer(
            "DENY", [f"the signed statements establish no mandate: {standing}"], "authority"
        )
        refused["authority_holds"] = False
        if standing in ("ended", "never_held", "unbound"):
            refused["reason_details"] = {"authority": standing}
        return refused
    unsigned = action_not_signed(request)
    if unsigned and unsigned != "told":
        return answer(
            "DENY", [f"no signed authorization of this exact step holds: {unsigned}"], "authority"
        )
    context = request.get("context")
    if isinstance(context, dict):
        interlocks = context.get("interlocks", [])
        if os.environ.get("ADC_VERIFY_READINGS") == "1":
            interlocks = [p for p in interlocks if verifies(p, context.get("sources", []))]
        locked = [
            p["tag"] for p in interlocks
            if p["tag"].endswith(".alarm_lockout") and p["value"] is True
        ]  # fmt: skip
        if locked:
            return answer("DENY", [f"interlock locked out: {locked[0]}"], "premise")
    premises = request["premises"]
    for field, code in (
        ("schema_errors", "malformed"),
        ("bound_errors", "limit"),
        ("limit_errors", "limit"),
    ):
        if errors := premises[field]:
            return answer("DENY", list(errors), code)
    if not premises["contract_known"] or not premises["writes"]:
        return answer("DENY", ["no valid bounded write"], "malformed")

    checks = premises["premises"]
    failed = [check["expr"] for check in checks if check["holds"] is False]
    if any(e.startswith(("authority(", "action_authorized(")) for e in failed):
        return answer("DENY", ["the proposer holds no authority for this step"], "authority")
    if failed:
        return answer("DENY", ["a required premise failed"], "premise")
    if any(check["holds"] is not True for check in checks):
        return answer("ABSTAIN", ["a required premise is unavailable"], "evidence")

    approval = premises["approval"]
    if approval in APPROVERS:
        return {
            **answer("VERIFY", ["this contract requires human approval"], "approval"),
            "required_approvers": APPROVERS[approval],
        }
    if approval != "none":
        return answer("ABSTAIN", ["approval requirement is unavailable"], "approval")
    return answer("ALLOW", ["the example policy accepted the proposed writes"], "policy")


def answer(verdict: str, reasons: list[str], code: str) -> dict[str, Any]:
    """Return the common answer envelope."""
    return {"schema": SCHEMA, "verdict": verdict, "reasons": reasons, "reason_codes": [code]}


def receipt(line: dict[str, Any]) -> None:
    """Append one receipt line to ``ADC_RECEIPTS_FILE``, if it is set."""
    path = os.environ.get("ADC_RECEIPTS_FILE")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write(json.dumps(signed(line), sort_keys=True) + "\n")


def main() -> int:
    """Read one request and return one JSON decision on standard output."""
    if sys.argv[1:] == ["--public-key"]:
        import base64  # noqa: PLC0415

        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: PLC0415

        key = signing_key()
        if key is None:
            print("set ADC_RECEIPTS_KEY_SEED first", file=sys.stderr)
            return 1
        raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        print(base64.b64encode(raw).decode("ascii"))
        return 0
    try:
        envelope = json.load(sys.stdin)
        request = envelope["request"]
        if request["schema"] != SCHEMA:
            raise ValueError("unsupported request schema")
        endpoint = envelope["endpoint"]
        if endpoint == "/outcome":
            if request.get("correlation_id"):
                receipt({"correlation_id": request["correlation_id"], "outcome": request["status"]})
            return 0
        if endpoint != "/evaluate":
            raise ValueError("unsupported endpoint")
        decision = decide(request)
        tie = request.get("correlation") or {}
        if tie:
            decision["decision_id"] = "example-" + tie["action_ref"][7:19]
            line = {
                "correlation_id": tie["correlation_id"], "action_ref": tie["action_ref"],
                "verdict": decision["verdict"], "decision_id": decision["decision_id"],
            }  # fmt: skip
            receipt(line)
            if signing_key() is not None:
                # The same receipt, signed, with the answer: checked at once when
                # the run was given the public key (ADC_GATE_RECEIPT_KEY).
                decision["receipt"] = signed(line)
        print(json.dumps(decision, sort_keys=True))
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        print(f"adapter request error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
