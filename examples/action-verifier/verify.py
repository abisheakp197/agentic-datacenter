# SPDX-License-Identifier: MIT
"""Check whether a signed authorization lets one exact step run.

A reference to copy or to port: the whole rule is ``holds`` below, and
``docs/reference/action-authorizations.md`` says the same in words. It shares
no code with Agentic-Datacenter and needs only the ``cryptography`` package.

    python examples/action-verifier/verify.py docs/reference/action-authorization-vectors.json

runs the test vectors, the same ones your own implementation should pass.
With ``--request FILE`` it reads one ``evaluate`` request of the wire format
and prints what the authorizations in it establish for that proposal.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCHEMA = "agentic_datacenter.action_authorization/1"
SIGNED = (
    "schema", "principal", "contract_id", "arguments", "signer", "issued_at_ms",
    "expires_at_ms", "reason",
)  # fmt: skip
# Why an authorization for this step does not hold, nearest last.
WHY = ("not_signed", "no_standing", "other_action", "not_yet", "expired", "used")


def numbers(value: Any) -> Any:
    """Each number as RFC 8785 (and JavaScript) writes it: 21.0 as 21."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        return [numbers(v) for v in value]
    if isinstance(value, dict):
        return {k: numbers(v) for k, v in value.items()}
    return value


def canonical(value: Any) -> bytes:
    """RFC 8785 for these values: keys sorted, no whitespace, UTF-8, numbers as above."""
    return json.dumps(
        numbers(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def signed_bytes(authorization: dict[str, Any]) -> bytes:
    """Return what is signed and addressed: the body as canonical JSON."""
    return canonical({name: authorization.get(name) for name in SIGNED})


def why_not(
    authorization: dict[str, Any],
    signers: list[dict[str, Any]],
    step: dict[str, Any],
    now_ms: int,
    used: list[str],
) -> str:
    """Return why *authorization* does not let *step* run; empty if it does.

    *step* is ``{"principal", "contract_id", "arguments"}``.
    """
    signature = authorization.get("signature") or {}
    if authorization.get("schema") != SCHEMA or signature.get("alg") != "Ed25519":
        return "not_signed"
    address = "sha256:" + hashlib.sha256(signed_bytes(authorization)).hexdigest()
    if authorization.get("id") != address:
        return "not_signed"
    signer = next((s for s in signers if s["name"] == authorization.get("signer")), None)
    if signer is None:
        return "no_standing"  # signed, perhaps, but by nobody the site lists
    if signature.get("key_id") != signer["key_id"]:
        return "not_signed"
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(signer["public_key"]))
        key.verify(base64.b64decode(signature["value"]), signed_bytes(authorization))
    except (InvalidSignature, ValueError, KeyError):
        return "not_signed"
    if any(authorization.get(k) != step[k] for k in ("principal", "contract_id")):
        return "other_action"
    if canonical(authorization.get("arguments")) != canonical(step["arguments"]):
        return "other_action"
    if authorization["issued_at_ms"] > now_ms:
        return "not_yet"
    if now_ms >= authorization["expires_at_ms"]:
        return "expired"
    if authorization["id"] in used:
        return "used"
    return ""


def holds(
    authorizations: list[dict[str, Any]],
    signers: list[dict[str, Any]],
    step: dict[str, Any],
    now_ms: int,
    used: list[str],
) -> dict[str, Any]:
    """Return ``{"holds": id or None, "why": reason}`` for *step* at *now_ms*.

    Only an authorization that reads as one for this step (principal, contract
    and arguments the same) is tried; of those that do not hold, the reason of
    the nearest is given. ``other_action`` when none reads as for this step,
    ``none_presented`` when nothing was presented.
    """
    nearest = -1
    for authorization in authorizations:
        same = all(authorization.get(k) == step[k] for k in ("principal", "contract_id"))
        if not same or canonical(authorization.get("arguments")) != canonical(step["arguments"]):
            continue
        why = why_not(authorization, signers, step, now_ms, used)
        if not why:
            return {"holds": authorization["id"], "why": ""}
        nearest = max(nearest, WHY.index(why))
    if nearest >= 0:
        return {"holds": None, "why": WHY[nearest]}
    return {"holds": None, "why": "other_action" if authorizations else "none_presented"}


def from_request(request: dict[str, Any]) -> dict[str, Any] | None:
    """What the authorizations of one ``evaluate`` request establish; None if it has none."""
    given = request.get("action_authorizations")
    if not given:
        return None
    proposal = request["proposal"]
    step = {
        "principal": given["principal"],
        "contract_id": proposal["contract_id"],
        "arguments": proposal["arguments"],
    }
    now = request["premises"]["time_ms"]
    return holds(given["authorizations"], given["signers"], step, now, given["used"])


def run_vectors(vectors: dict[str, Any]) -> int:
    """Run every query of a vectors file and say which, if any, gave another answer."""
    by_id = {a["id"]: a for a in vectors["authorizations"]}
    wrong = 0
    for query in vectors["queries"]:
        shown = (
            [by_id[i] for i in query["presented"]] if "presented" in query else list(by_id.values())
        )
        got = holds(shown, vectors["signers"], query, query["now_ms"], query["used"])
        if got != query["expected"]:
            wrong += 1
            print(f"FAIL {query['title']}: {got} != {query['expected']}")
    print(f"{len(vectors['queries']) - wrong} of {len(vectors['queries'])} queries as expected")
    return 1 if wrong else 0


def main(argv: list[str] | None = None) -> int:
    """Run the vectors, or read one request."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("vectors", nargs="?", help="a vectors file to run")
    parser.add_argument("--request", help="an evaluate request to read")
    args = parser.parse_args(argv)
    if args.request:
        with open(args.request, encoding="utf-8") as handle:
            print(json.dumps(from_request(json.load(handle)), sort_keys=True))
        return 0
    if not args.vectors:
        parser.error("give a vectors file or --request")
    with open(args.vectors, encoding="utf-8") as handle:
        return run_vectors(json.load(handle))


if __name__ == "__main__":
    sys.exit(main())
