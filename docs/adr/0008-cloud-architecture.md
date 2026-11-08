# ADR 0008 — Cloud control plane: 2 vCPU / 2 GiB, single process, loopback-first

Status: accepted (P5-01)

## Context

The v6 plan requires a hosted control plane that carries accounts, workspaces,
device pairing, task offers, event sync, file transfer, budgets and an operator
console, sized for a **2 vCPU / 2 GiB** instance in the pre-production phase. It
must never become the place where research code runs: experiments stay on the
user's machine, because that machine holds the datasets, the GPU and the trust the
user already granted to the desktop app.

Constraints discovered while building P1–P4:

- The desktop keeps a local sidecar (Python) that already owns the device's
  identity, credentials and process supervision. Duplicating that authority in the
  cloud would create two sources of truth for "who may run what".
- The operator console is a browser app served statically; the browser is an
  untrusted client that must never see device private keys.
- We are explicitly not buying cloud resources in this phase, so the design has to
  be *measurable* on one workstation, and must degrade honestly (unknown price →
  `null`, not `0`).

## Decision

1. **One ASGI process, one PostgreSQL database, no worker fleet.** FastAPI served by
   uvicorn, four tables of state per concern, migrations applied on deploy. No
   Redis, no Celery, no message broker: the only async channel is a WebSocket that
   the desktop dials **out** to.
2. **The desktop dials out; the cloud never dials in.** `wss://…/v1/devices/ws` with a
   signed hello (`deviceId|ts|nonce`, Ed25519, 120 s skew window, single-use nonce).
   No listener is opened on the user's machine. This is also what makes NAT and
   corporate firewalls a non-issue.
3. **Task offers are two-phase.** A browser user *offers* work to a device; the
   device decides. A device that is `pending` or `revoked` cannot be offered work at
   all, and the offer decision is device-scoped rather than user-scoped.
4. **Files are opt-in, encrypted at rest, and tenant-scoped.** Upload requires
   `selected: true`, an allow-listed content type and a size ceiling; bytes are
   sealed with AES-GCM under the master key before they touch disk, and download is
   a membership-checked route, never a public URL.
5. **Budgets are reserved, then settled.** `admit` reserves against the workspace's
   monthly ceiling before the model is called; `settle` writes the actual usage and
   releases the reservation. A duplicate `settle` is a conflict, not a silent
   double-charge. Unknown model pricing is recorded as `null` and surfaced as
   "unknown", never as a zero cost.
6. **One master key, sealed at the edge.** `RF_MASTER_KEY` (≥32 bytes) is the only
   long-lived secret; it wraps device BYOK keys and the backup format. Passwords use
   `scrypt` (N=2^14, r=8, p=1), sessions store only `sha256` of the token, and CSRF is
   a double-submit cookie with an origin allow-list.
7. **Measurement is local until it is rented.** The P95 budget in the plan is a cloud
   number. Until an instance exists, the load probe records a workstation baseline
   and the evidence file states `notACloudMeasurement: true`.

## Threat model (what this design is defended against)

| Threat | Control |
| --- | --- |
| Credential stuffing | scrypt hashes, generic error text, 10 failures / 15 min → 429, `locked_until` |
| Account enumeration | register and reset answer identically for known and unknown addresses |
| Session theft | `HttpOnly` + `SameSite` + `Secure` (prod), token hash at rest, rotation on login |
| CSRF | double-submit cookie + origin allow-list on every unsafe method |
| Cross-tenant access | every route resolves membership through `TenantPolicy`; UUIDs are compared as text |
| Stolen device key | pairing code TTL 10 min, single use, 5 attempts; revoke flips the device to `revoked` and blocks sync immediately |
| Replay of hello frames | nonce cache + 120 s clock window |
| Malicious upload path | `../`, absolute and drive-letter paths refused; zip-slip rules reused from the market installer |
| Data exfiltration via logs | event payloads redact `api_key`/`token`/`password`/`secret`/`authorization` before storage |
| Backup leak | backup file is a sealed blob; wrong key or tampering fails closed |
| Supply chain | no new runtime service; every dependency pinned and licence-audited in P4-03 |

## Rejected alternatives

- **Redis + worker queue.** A 2 vCPU box does not need a second stateful service; a
  single process with `pg_advisory_xact_lock` gives the same ordering guarantee for
  event sequence numbers.
- **Cloud-executed experiments.** Would need datasets and GPUs in the cloud, which
  contradicts the "local execution, cloud coordination" product promise and the
  licence boundary of the local tooling.
- **JWT in `localStorage`.** Reachable by any XSS; double-submit cookie plus
  server-side session records allows real revocation.
- **Presigned object-store URLs.** Introduces a second trust surface and an external
  dependency; membership-checked streaming covers the same need at this scale.

## Consequences

- Horizontal scale-out is deliberately out of scope; the WebSocket fan-out assumes
  one process. Growing past it means a shared pub/sub layer and is a new ADR.
- The desktop connector ships in the Python sidecar rather than in Rust: the device
  key already lives in the sidecar's keystore, and a Rust task would have to
  duplicate that handling. P5-08's acceptance ("no local port is opened") holds; the
  implementation language is a documented deviation.
- Model routing and budget enforcement live in a library (`runtime/cloud/gateway.py`),
  not behind a live upstream model call, because no paid key is available in this
  phase. The plan's "real model token accounting through the gateway" is therefore
  **not** proven end to end; it is proven at the storage and reservation level.
- The load numbers in `evidence/p5_load.json` describe one workstation. They must be
  re-measured on the rented instance before any capacity claim.
