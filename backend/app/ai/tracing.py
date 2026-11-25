"""Optional Langfuse tracing, fed by the same hook as the usage log (see usage.record). Off unless configured."""


def export(call: dict) -> None:
    return None
