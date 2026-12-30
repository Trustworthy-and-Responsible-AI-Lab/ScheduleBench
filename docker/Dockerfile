# Toolchain image for building and running generated schedulers.
#
# `schedulebench run` mounts the repository at /repo and runs
# `python3 -m schedulebench run --evaluate-sample ...` in this image:
# the code comes from the mount, the image supplies only the toolchain.
#
# Pinned for reproducibility: the base image by digest (multi-arch index:
# python 3.12.14, Debian 12.15), Debian packages by the bookworm release.
# The exact gcc / g++ / make / python versions are written to
# /etc/sched-toolchain.txt at build time and recorded in every
# build.json under "toolchain".

FROM python:3.12-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e

# Models have picked C, C++ and Python; build-essential brings gcc, g++,
# make and the C library headers.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/* \
    && { gcc --version | head -1; g++ --version | head -1; \
         make --version | head -1; python3 --version; } \
       > /etc/sched-toolchain.txt

WORKDIR /repo
