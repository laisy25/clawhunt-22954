# SoftRaster task environment: C++17 toolchain + Python 3 for the verifier.
# The base image carries g++, make and python3, so both the build and the
# agent runtime need no network access.
FROM python:3.12-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY workspace/ /app/
RUN make -C /app
