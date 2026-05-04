from __future__ import annotations
import io
import signal
import sys
import traceback
from contextlib import redirect_stderr, redirect_stdout

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Python Code Executor", version="1.0.0")


class CodeRequest(BaseModel):
    code: str
    timeout_s: int = 25
    max_output: int = 512 * 1024  # 512 KB


class CodeResult(BaseModel):
    stdout: str
    stderr: str
    success: bool
    error: str | None = None


def _timeout_handler(signum, frame):
    raise TimeoutError("Execution exceeded time limit")


@app.post("/execute", response_model=CodeResult)
async def execute_code(req: CodeRequest) -> CodeResult:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()

    signal.signal(signal.SIGALRM, _timeout_handler)
    signal.alarm(req.timeout_s)

    namespace: dict = {}
    try:
        with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
            exec(compile(req.code, "<analyst>", "exec"), namespace)  # noqa: S102
        signal.alarm(0)
        return CodeResult(
            stdout=stdout_buf.getvalue()[: req.max_output],
            stderr=stderr_buf.getvalue()[: req.max_output],
            success=True,
        )
    except TimeoutError as e:
        return CodeResult(stdout="", stderr="", success=False, error=str(e))
    except Exception:
        return CodeResult(
            stdout=stdout_buf.getvalue(),
            stderr=stderr_buf.getvalue(),
            success=False,
            error=traceback.format_exc(),
        )
    finally:
        signal.alarm(0)


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
