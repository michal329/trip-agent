"""Hand-written agent harness: one file per responsibility.

Every module prints what it does at runtime, prefixed with its file name,
so a run log shows which part of the harness did each step.
"""


def tracer(filename: str):
    def log(message: str) -> None:
        print(f"[{filename}] {message}", flush=True)
    return log
