ARG PYTHON_VERSION=3.13.18-slim
FROM python:${PYTHON_VERSION}
ARG CASSANDRA_DRIVER_VERSION
RUN pip install --no-cache-dir cassandra-driver==${CASSANDRA_DRIVER_VERSION}
CMD ["python", "/scripts/init.py"]
