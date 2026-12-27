# ADR 0001: One access rule, with row-level security behind it

- **Status:** accepted
- **Date:** 2026-12-26
- **Milestone:** M1

## Context

Users belong to workspaces and must never see documents they may not read. Later
milestones add search, caching and an agent, each a new path to the same documents.
This touches design rules 1, 3, 6 and 8.

## Decision

A user reads a document when they are a member of its workspace and it is either
visible to the workspace or theirs. The rule lives in `app/core/access.py` as a SQL
condition, and Postgres row-level security states it again. A token says only who the
user is; memberships are read from the database on each request.

## Alternatives considered

- **Check in each route:** one forgotten check is a leak.
- **Application rule only:** a query that skips it returns everything.
- **Row-level security only:** permissions become hard to read and test in code, and a
  misconfigured database role disables them without any error.
- **Roles inside the token:** fewer queries, but a removed member keeps access until
  the token expires.
- **A separate authorisation service (OpenFGA, SpiceDB):** worth it for nested groups
  or per-document sharing, neither of which we have.

## Consequences

The rule is written twice, so both copies must change together; the leakage test fails
if they disagree. Each request costs extra queries. Row-level security does not protect
against a compromised application; see the [threat model](../threat-model.md).

## Results that surprised us

Nothing yet.
