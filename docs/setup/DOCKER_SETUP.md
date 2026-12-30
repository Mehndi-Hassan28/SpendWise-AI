# Docker Setup

The frontend can run as a standalone Next.js container using Node.js 22 LTS. The image uses a multi-stage build and runs the production server as a non-root user. It includes only the standalone server and static assets.

The frontend build runs a post-build packaging script that copies Next.js static assets into `.next/standalone`. This is required because Next.js standalone output does not include those assets by default. The local `npm start` command and Docker image both use the same standalone server layout.

## Build the frontend image

From the repository root:

```bash
docker build -t spendwise-ai-frontend ./frontend
```

## Run the container

```bash
docker run --rm --name spendwise-ai-frontend -p 3000:3000 --env-file ./frontend/.env.example spendwise-ai-frontend
```

Open [http://localhost:3000](http://localhost:3000). Stop the container with `Ctrl+C`.

The example environment file only configures the Next.js server port and bind address. It contains no secrets or backend URL. The frontend remains mock-data-only.

## Docker Compose

There is no Compose configuration or backend service in this repository, so this setup uses `docker build` and `docker run` without adding an orchestration file. The frontend image can be added to a future Compose stack alongside backend services when those are implemented.

## Files

- `../../frontend/Dockerfile` — Node 22 multi-stage production image.
- `../../frontend/.dockerignore` — excludes Git metadata, local dependencies/build output, and environment files from the build context (except `.env.example`).
- `../../frontend/.env.example` — non-secret runtime configuration for the container.
