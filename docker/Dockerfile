# Solver worker image: Python + gurobipy only. The license (WLS) is mounted
# read-only at run time, never baked into the image.
FROM python:3.12-slim
RUN pip install --no-cache-dir gurobipy==13.0.2
ENV GRB_LICENSE_FILE=/licenses/gurobi.lic
WORKDIR /work
