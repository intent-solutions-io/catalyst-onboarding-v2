#!/bin/sh
# The Wolfi build includes CPython's 3.14 FIPS fix (python/cpython#160984).
# Install the same signed interpreter package for production and the test suite.
set -eu
# The base image's mirror (apk.cgr.dev) answers package downloads with an HTTP 303 that its apk-tools 2.14 does not
# follow (reported as "Permission denied"). Install from the official Wolfi repository, whose signing key ships in the
# image, so signature verification stays on. Every apk add in this repository names the same repository.
apk add --no-cache --repositories-file /dev/null -X https://packages.wolfi.dev/os python-3.14=3.14.10_git20261118-r0 py3.14-pip ca-certificates-bundle tzdata
