# Solver worker image: Python + gurobipy only. The license (WLS) is mounted
# read-only at run time, never baked into the image.
#   docker build --build-arg GUROBI_VERSION=11.0.1 -t or-opt-solver:11.0.1 docker/
ARG PYTHON_VERSION=3.11
FROM python:${PYTHON_VERSION}-slim
ARG GUROBI_VERSION=13.0.2
RUN pip install --no-cache-dir "gurobipy==${GUROBI_VERSION}" numpy scipy
ENV GRB_LICENSE_FILE=/licenses/gurobi.lic
WORKDIR /work
