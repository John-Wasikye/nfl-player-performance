# The base image is the official python image, pulled from its Amazon ECR Public mirror (Docker Hub
# refused CI's anonymous pulls) and pinned by digest so it changes only through a reviewed pull request.
# Dependabot moves the digest. Reason: docs/dependencies.md.
# Build stage: install the package and its dependencies into an isolated prefix.
FROM public.ecr.aws/docker/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder
WORKDIR /build
# Every package comes from the lockfile, pinned and checked against its hash, so the image installs
# exactly what CI tested and what the laptop runs. The project itself goes in after, without deps.
COPY requirements.txt pyproject.toml ./
COPY pipeline ./pipeline
RUN pip install --no-cache-dir --prefix=/install --require-hashes -r requirements.txt \
    && pip install --no-cache-dir --prefix=/install --no-deps .

# Runtime stage: only the installed packages and the dbt project, running as a non-root user.
FROM public.ecr.aws/docker/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
COPY --from=builder /install /usr/local
# LightGBM needs the OpenMP runtime, which the slim image does not include.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app
USER app
WORKDIR /home/app
# Fetch DuckDB's S3 extension now: it downloads over plain HTTP, which the task's security group
# (HTTPS egress only) would block at run time.
RUN python -c "import duckdb; duckdb.connect().install_extension('httpfs')"
COPY --chown=app:app dbt ./dbt
# dbt writes build output and logs next to the project by default; keep them out of the image.
ENV DBT_DIR=/home/app/dbt \
    DBT_TARGET_PATH=/tmp/dbt-target \
    DBT_LOG_PATH=/tmp/dbt-logs \
    DBT_SEND_ANONYMOUS_USAGE_STATS=False
ENTRYPOINT ["nfl-pipeline"]
CMD ["--help"]
