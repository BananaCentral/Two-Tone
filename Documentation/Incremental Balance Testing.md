# Incremental balance testing

The [Hierarchical Performance Testing Standard](Hierarchical%20Performance%20Testing%20Standard.md)
defines result versions and reuse.

```bash
python3 reborn/run_rating.py complete --workers 8 --output Reports/hierarchy.json
python3 reborn/run_rating.py complete --workers 8 --no-cache
```

Results persist in `.cache/hierarchy.sqlite3` by default. Use `--cache-path`
to choose a database. Rebuild the release Rust library after changing Rust
code. The version manifest includes component hashes, the binary, source
fingerprints, encounter definitions and the test schedule. Shared code changes
conservatively invalidate prior results. Failed stages are not published.
