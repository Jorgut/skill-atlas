# Optional observer image for `security sandbox run --trace`.
# Build: docker build -t skill-atlas-sandbox-observer:local examples/sandbox-trial-observer
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends strace \
 && rm -rf /var/lib/apt/lists/*
