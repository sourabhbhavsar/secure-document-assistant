# Secure Document Assistant

A multi-user document assistant, built as a follow-along tutorial for backend engineers moving into applied AI.

> **Status: M1 and most of M2 are complete; M3 is in progress.** Users can log in and read the documents they are allowed to see, row-level security enforces the same rule a second time, and leakage tests check both against random users and documents. Uploads are processed in the background into chunks with embeddings. You can search your own documents; there is no answering yet, so there are no results to report.

## What it will be

Users log in and belong to workspaces with one of three roles: owner, editor or viewer. They upload documents and ask questions. The assistant answers only from documents that user is allowed to see, cites the exact passage behind each claim, and says "not covered" when the permitted documents do not answer the question.

The hard part is not the answering. It is making sure that a document a user cannot see never affects the answer. That includes the citation, a quote, a hint that the file exists, and the ranking of results.

## The running example

- **Alice** works in HR. She uploads `salary-bands-2026.md`, a private file.
- **Bob** works in Engineering. He can see the shared `engineering-handbook.md`.
- Bob asks: *"What are the salary bands?"*

The system must not answer from Alice's file, cite it, quote it, or hint that it exists. The answer Bob gets should be "not covered" in the same words it would use for a question with no documents at all. Every milestone exists to make that guarantee hold, and each one will have a test that tries to break it.

Only synthetic documents are used: Alice, Bob, a private HR file, an engineering runbook and a shared handbook. No real private data goes in, and nothing leaves your machine except synthetic text sent to a hosted model.

## Architecture

![Architecture: the web UI and MCP client reach one core service, which owns the permission decisions. The core service uses Postgres with pgvector, a queue and worker, object storage, an LLM and Langfuse.](docs/architecture.svg)

The web API, the remote MCP server and the agent all call the same core service. Permission logic lives only there, so a bug in one entry point cannot grant access the core service would refuse.

## How one question is answered

![Request flow: question and token, then input guards, permission-filtered retrieval and rerank, sufficiency gate, grounded generation, structured output check, claim verification, output guards, cited answer. The gate, the output check and the verification can each end in "not covered".](docs/request-flow.svg)

Three checks can each end in "not covered" instead of an answer: the sufficiency gate, the structured output check and claim verification. The dashed orange paths show them.

## Design rules

These rules are fixed. Breaking one needs an ADR that says why.

1. **One core service.** The web API, the MCP server and the agent all call it, and permission logic lives only there.
2. **Filter before ranking.** Permission filtering happens inside the retrieval query. Retrieving everything and hiding results afterwards leaks through citations and hurts recall.
3. **Identity comes from the token, never the model.** No tool takes a `user_id` argument. The server derives the user from the token on every path, including MCP.
4. **Code checks before model judgement.** Code decides whether a quote exists and whether a citation is permitted. A judge model only assesses what code cannot check.
5. **Cache keys include permissions.** A cached answer shared across users with different access is a data leak.
6. **Two layers of enforcement.** The core service checks access, and Postgres row-level security checks it again in the database.
7. **Zero leakage tolerance.** Quality scores may have thresholds. A permission leak blocks a merge.
8. **Default deny.** An unauthenticated or unauthorised request is refused unless a rule allows it.

## Milestones

| # | Milestone | What it adds | Status |
|---|---|---|---|
| M1 | Foundation | Login, workspaces, permissions, row-level security, leakage tests | Done |
| M2 | Async ingestion | Background ingestion, deletion, injection flags | Done, except scanned pages, tables, images and PII checks |
| M3 | Permission-aware answering | Filtered retrieval, grounded answers, quote checks, abstention, guardrails | In progress |
| M4 | Audit and evals | Audit log, tracing, feedback, LLM-as-judge with rubrics, eval gates in CI | Not started |
| M5 | Agent path | Agent path, model routing, remote MCP | Not started |
| M6 | Approved write | One write action with human approval | Not started |
| M7 | Deployment (optional) | Google Cloud deployment, monitoring, teardown | Not started |

Work through them in order, because each depends on the one before.

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with the
`nomic-embed-text` model (`ollama pull nomic-embed-text`).

```
make env     # creates .env with random passwords and secrets
uv sync      # installs Python 3.12 and the dependencies
make up      # starts Postgres with pgvector and file storage (SeaweedFS), the queue (Redis) and the worker
make migrate # creates the tables
make seed    # loads Alice, Bob and their documents
make reindex # embeds them
make test
make run     # then open http://localhost:8000
```

Open http://localhost:8000 and log in as Alice (or `bob@example.com`) with the `SEED_PASSWORD`
from your `.env`. The page is a small test client, plain HTML and JavaScript in `app/web/`.
You can also call the API directly:

```
curl -s localhost:8000/login -H 'content-type: application/json' \
  -d '{"email":"alice@example.com","password":"<SEED_PASSWORD>"}'
curl -s localhost:8000/me -H 'authorization: Bearer <access_token>'
curl -s localhost:8000/documents -H 'authorization: Bearer <access_token>'
```

## How leakage is tested

`tests/test_leakage.py` builds random users, workspaces, roles and documents, and compares the core rule, row-level security and the API with a plain-Python model of who may see what. One more test deliberately makes a database policy allow everything and checks that the comparison fails.

The [threat model](docs/threat-model.md) lists each way data could leak, what stops it and which test proves it, along with the gaps still open. The reasons for the design are in [ADR 0001](docs/adr/0001-access-model.md).

## Measuring search

`make eval` loads the documents in `evals/corpus/` into a temporary workspace, asks the
questions in `evals/golden.json` through the real search, and reports recall@1, 3 and 5, MRR
and any leak. A single leak fails the run. It then removes what it loaded.

## Free path and hosted path

You can finish the core project without paying for anything. Put each model behind one small interface, so switching paths is a configuration change.

| Part | Free path | Hosted path |
|---|---|---|
| Answering and agent | Ollama, for example `llama3.1:8b` | Claude API |
| Judge | A larger Ollama model, for example `qwen2.5:14b` | A Claude model |
| Embeddings and reranking | `nomic-embed-text` in Ollama, local cross-encoder | Same |
| Tracing and evals | Self-hosted Langfuse | Self-hosted or Langfuse cloud |
| Deployment (M7) | Docker Compose on your machine | Google Cloud |

The free path is slower, and answer quality and attack resistance can differ, so measure your own numbers. Record the cost of every model call from M3 onwards.

## Repository layout

```
app/
  api/        FastAPI routes, login
  web/        test page (plain HTML, CSS, JavaScript)
  core/       permissions, retrieval, answering, guardrails
  agent/      LangGraph graph and tools
  mcp/        remote MCP server
  worker/     ingestion jobs
  db/         models, RLS policies
migrations/   Alembic migrations
db/init/      first-run database setup (restricted app role)
evals/        golden set, rubrics, judge prompts, results
tests/        unit, leakage and property-based tests
seed/         synthetic users and documents
docs/
  adr/        decision records
  architecture.svg
  request-flow.svg
docker-compose.yml
.env.example
```

## Licence

Not chosen yet.
