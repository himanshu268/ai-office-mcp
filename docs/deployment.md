# Deployment Guide

## Local development

```bash
make dev          # Postgres + Redis + backend in Docker compose
make dev-down     # Stop the stack
```

Backend on `:8000`, Postgres on `:5432`, Redis on `:6379`. The compose stack also brings up the gateway on `:8080`.

For frontend dev:

```bash
cd packages/office-mcp-frontend
npm run dev       # http://localhost:3000
```

## Docker

Pre-built images on GHCR (when published):

| Image | Purpose |
|---|---|
| `ghcr.io/ai-office-mcp/engine:<tag>` | FastAPI backend (Python 3.12) |
| `ghcr.io/ai-office-mcp/gateway:<tag>` | WebSocket + SSE gateway (Node 20) |
| `ghcr.io/ai-office-mcp/frontend:<tag>` | Next.js frontend (Node 20) |

Build locally:

```bash
docker build -f infra/docker/Dockerfile.python   -t mcp-engine   packages/office-mcp-py
docker build -f infra/docker/Dockerfile.gateway  -t mcp-gateway  packages/office-mcp-gateway
docker build -f infra/docker/Dockerfile.frontend -t mcp-frontend packages/office-mcp-frontend
```

## Kubernetes (Helm)

```bash
helm install mcp ./infra/helm/ai-office-mcp                  # small (default)
helm install mcp ./infra/helm/ai-office-mcp -f values-medium.yaml
helm install mcp ./infra/helm/ai-office-mcp -f values-enterprise.yaml
```

### Profiles

| Profile | Engine replicas | Gateway replicas | Frontend replicas | Datastores |
|---|---|---|---|---|
| `small` | 1 | 1 | 1 | Embedded Redis, managed Postgres |
| `medium` | 2 | 3 | 2 | Standalone Redis, managed Postgres |
| `enterprise` | HPA 4–20 | HPA 4–20 | HPA 2–10 | Redis Cluster, partitioned Postgres |

Override anything with `--set engine.image.tag=v1.0.0`.

### Ingress

By default the chart exposes a single `Ingress` routing:

- `/api/*` → engine
- `/ws/*` → gateway
- `/` → frontend

Disable with `--set ingress.enabled=false`.

## Required environment

| Variable | Used by | Default |
|---|---|---|
| `DATABASE_URL` | engine | `postgresql://mcp:mcp_dev@localhost:5432/ai_office_mcp` |
| `REDIS_URL` | engine, gateway | `redis://localhost:6379` |
| `NEXT_PUBLIC_API_URL` | frontend | `http://localhost:8000` |
| `GATEWAY_PORT` | gateway | `8080` |

## Migrations

```bash
make migrate
```

Runs `office_mcp.persistence.migrate` against `DATABASE_URL`.

## Health checks

- Engine: `GET /health`
- Gateway: `GET /healthz`
- Frontend: `GET /`

All three are wired into the Helm chart's liveness and readiness probes.
