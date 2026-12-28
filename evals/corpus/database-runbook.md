# Database runbook

## Backups

The database is backed up every night and backups are kept for 14 days.

## Restore

To restore, create a new instance from the snapshot, check row counts, then switch the connection string.

## Migrations

Run schema migrations before deploying the code that needs them. Never drop a column in the same release that stops using it.
