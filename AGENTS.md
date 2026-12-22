# Two-Tone development

## Rust setup and checks

- Work from the repository root so Cargo picks up the vendored dependencies in
  `.cargo/config.toml`.
- The pinned Rust version and components are in `rust-toolchain.toml`.
- For Reborn checks, run `python3 reborn/rust_toolchain.py setup` first.
  It reuses an available pinned toolchain or installs one under `.rust-tools/`.
  Downloads require network access to the official Rust distribution server.
- Run commands through `python3 reborn/rust_toolchain.py run -- COMMAND ...`
  so each shell receives the correct toolchain environment. For example:
  `python3 reborn/rust_toolchain.py run -- python3 reborn/check_change.py`.
- Use `python3 reborn/rust_toolchain.py run -- cargo clippy --manifest-path reborn/Cargo.toml --offline --all-targets -- -D warnings`
  for strict lint checks.
- When changing the pinned version, update `.devcontainer/Dockerfile` to match
  and verify the standard checks. The dev container provides a preinstalled
  toolchain where the workspace supports development containers.
- If downloads are blocked, report the specific setup failure. Do not disable
  TLS verification. The toolchain cache may disappear with the workspace.
