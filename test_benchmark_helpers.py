"""Adapters for deterministic tests of the batched benchmark pipeline."""


def phase_from_batch(batch):
    """Adapt a single-job test double to execute_phase's interface."""
    def execute(pool, jobs, cache, **kwargs):
        return [batch(job) for job in jobs]
    return execute
