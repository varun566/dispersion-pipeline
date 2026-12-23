# Image for the API and for the one-off job that creates the sample runs.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
# Install the dependencies first, so a code change does not reinstall them.
RUN mkdir dispersion api && touch dispersion/__init__.py api/__init__.py \
    && pip install --no-cache-dir . && pip uninstall -y dispersion-pipeline
COPY dispersion ./dispersion
COPY api ./api
COPY configs ./configs
COPY results ./results
RUN useradd --create-home app && mkdir -p /data/runs && chown -R app /data
USER app
ENV RUNS_DIR=/data/runs NUMBA_CACHE_DIR=/data/numba PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
