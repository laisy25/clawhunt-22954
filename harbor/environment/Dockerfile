# SoftRaster task environment: C++17 toolchain + Python 3 for the verifier.
# The base image carries g++, make and python3, so both the build and the
# agent runtime need no network access.  The digest pins the verified image.
FROM python:3.12-bookworm@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY workspace/ /app/
RUN make -C /app
