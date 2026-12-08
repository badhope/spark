# Spark 1.5.12 accounts build — low-memory server image.
# Build context is the repository root:
#   docker build -f deploy/spark/Dockerfile -t spark:1.5.12-accounts .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1 \
    PYTHONPATH=/app/src:/opt/venv/lib/python3.12/site-packages

# Runtime dependencies are staged ahead of the build so the 2 GB host does not
# have to resolve and download a large dependency graph at build time.
COPY spark-runtime.tar.gz /tmp/spark-runtime.tar.gz
RUN mkdir -p /opt/venv/lib/python3.12/site-packages \
    && tar -xzf /tmp/spark-runtime.tar.gz -C /opt/venv/lib/python3.12/site-packages \
    && rm -f /tmp/spark-runtime.tar.gz \
    && useradd --create-home --uid 10001 spark \
    && mkdir -p /workspace /home/spark/.spark \
    && chown -R spark:spark /workspace /home/spark

COPY src /app/src
# pyproject 参与版本解析（spark.__version__ 优先读它，避免预构建依赖树里的旧元数据）
COPY pyproject.toml /app/pyproject.toml

USER spark
WORKDIR /workspace

EXPOSE 8011

# Bind inside the container on all interfaces; compose publishes only 127.0.0.1:8011.
# Binding 127.0.0.1 here would make the Docker port mapping unreachable from Caddy.
CMD ["python", "-m", "spark.entrypoint", "web", "--host", "0.0.0.0", "--port", "8011", "--workdir", "/workspace"]
