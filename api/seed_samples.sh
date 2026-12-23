#!/bin/sh
# Create the two sample runs, study them and load them. Finished steps are skipped on later starts.
set -eu
for name in nominal high_wind; do
    python -m dispersion.orchestrate local --config "configs/$name.yaml"
    python -m dispersion.sensitivity "$RUNS_DIR/$name"
done
python -m dispersion.load_postgres "$RUNS_DIR/nominal" "$RUNS_DIR/high_wind"
