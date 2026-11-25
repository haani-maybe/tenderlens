# Langfuse (self-hosted tracing)

Traces every model call TenderLens makes (extraction, Q&A, relevance, embeddings): model, token usage, our estimated cost,
latency, errors, and the prompt and output. It runs as its own Docker stack, separate from the app, and nothing leaves
your machine. The always-on spend log (`llm_calls` table, `python -m eval.cli usage`) works without it.

## Start it

```bash
cp langfuse/.env.example langfuse/.env      # then put a long random value in every line (see the file)
docker compose -f langfuse/docker-compose.yml --env-file langfuse/.env up -d
```

Open http://localhost:3000, **sign up** (the first account is local to this instance), create an organisation and a
project, then **Settings -> API Keys -> Create new API key**. Put the two keys in the project's `.env`:

```
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

and restart the backend: `docker compose up -d backend`. From Docker the backend reaches Langfuse at
`http://host.docker.internal:3000` (the default `LANGFUSE_HOST`).

Use the app (open a tender, ask a question) and look under **Tracing** in Langfuse.

## Notes

- Tracing is off while the two keys are empty. Failures in tracing never affect the app.
- `LANGFUSE_CAPTURE_CONTENT=false` sends only metadata (no prompts or outputs); `LANGFUSE_MAX_CHARS` clips what is sent
  (default 20000 characters per prompt/output, because a whole tender is much longer).
- The stack uses about 2-4 GB of RAM while running. Stop it with
  `docker compose -f langfuse/docker-compose.yml down` (add `-v` to delete its stored traces).
- Cost shown in Langfuse is our own estimate from list prices in `backend/app/ai/usage.py` (`PRICES`); check them against
  the provider's pricing page.
