# Single-node Slurm for development and tests. It is a real scheduler on one machine, not a cluster.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends slurm-wlm munge procps \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /deps
COPY pyproject.toml README.md ./
RUN mkdir -p dispersion api && touch dispersion/__init__.py api/__init__.py && pip install --no-cache-dir . \
    && pip uninstall -y dispersion-pipeline
COPY slurm/docker/entrypoint.sh /entrypoint.sh
WORKDIR /work
ENV PYTHON=python3
ENTRYPOINT ["bash", "/entrypoint.sh"]
