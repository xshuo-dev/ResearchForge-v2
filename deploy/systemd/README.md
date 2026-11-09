# Service files

- `researchforge-backup.service` — one-shot dump via `deploy/scripts/backup.sh`.
- `researchforge-backup.timer` — runs it every 6 hours and on boot.

Install both, then `systemctl enable --now researchforge-backup.timer`. `OnFailure=` is left empty
on purpose: wire it to whatever alerting the owner uses (mail, ntfy, a monitoring agent) rather than
committing a vendor choice into this repository.
