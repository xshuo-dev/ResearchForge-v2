# RC21.3 — Project-Level RBAC

Date: 2026-12-01
Status: **PASS**

## 1. Problem

Before RC21.3 the sidecar authenticated only the *process* (`X-RF-Token`, per launch). Any
request that held the token could read or mutate every project. The UI hid some actions, but
hiding a button is not a security boundary.

## 2. Design

| Piece | Implementation |
|---|---|
| Identity | `X-RF-User` header → `users.user_id`; absent header = `local-owner` (desktop launch user) |
| Roles | global `admin` / `member`; per-project `viewer` < `editor` < `owner` |
| Tables (schema v33) | `users`, `project_members`, `permission_audit` |
| Backfill | `local-owner` seeded as admin; granted `owner` on every existing `projects` / `thesis_projects` row |
| Enforcement | `Sidecar._rbac_guard()` runs before route dispatch for every `/v1/projects/<id>/…` and `/v1/thesis/<id>/…` |
| Deny rule | unknown principal → 403; non-member → 403; insufficient role → 403 |
| Audit | every allow/deny writes `permission_audit` (user, project, action, allowed, role) |
| Admin-only | `/v1/users`, `/v1/permission-audit` |
| List filtering | `GET /v1/projects` returns only projects the principal belongs to (admins see all) |
| Ownership on create | creating a project grants the creator `owner` |

Code: `runtime/security/rbac.py`, `runtime/sidecar/store.py` (migration 33),
`runtime/sidecar/server.py` (`_rbac_guard`, users/members/audit routes),
HTTP `_dispatch` forwards `X-RF-User`.

## 3. Why the upgrade cannot lock a user out

Migration 33 seeds `local-owner` and backfills membership for all pre-existing projects in the
same transaction. The desktop app sends no `X-RF-User`, so it resolves to `local-owner`, which
is also an admin. Existing single-user installs therefore behave exactly as before.

## 4. Tests (real SQLite, real dispatch)

`tests/integration/test_rc21_rbac.py` — **10 passed**:

1. migration seeds `local-owner` admin, schema = 33
2. creating a project grants the creator `owner`
3. unknown principal → 403
4. non-member → 403 and a denial row appears in `permission_audit`
5. viewer can read, cannot write (`lacks edit`)
6. editor can write, cannot manage members (`lacks owner`)
7. project list is filtered per principal
8. revoking membership removes access
9. `local-owner` cannot be revoked
10. non-admin cannot list users

```
$ .venv\Scripts\python.exe -m pytest tests/integration/test_rc21_rbac.py -q
..........                                                               [100%]
10 passed in 1.11s
```

## 5. Remaining gaps

| Gap | Impact | Status |
|---|---|---|
| No password/session authentication — identity is a header | fine for a local loopback sidecar; not sufficient for a multi-user server | NOT_VERIFIED for hosted deployment |
| No per-resource ACLs below project level | file-level isolation relies on project root + RBAC | PARTIAL |
| `permission_audit` is not rotated | grows unbounded | minor |

## 6. Verdict

Server-side project RBAC: **PASS** for the local product. Hosted multi-tenant authentication is
explicitly out of scope and is not claimed.
