FROM rust:1.100.1-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && rustup component add --toolchain 1.100.1 rustfmt clippy
