import asyncio
import codecs
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path


def group_options():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def windows_job(pid):
    """Catch descendants even if their intermediate parent exits before taskkill."""
    import win32api
    import win32job
    import win32con

    job = win32job.CreateJobObject(None, "")
    limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
    handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
    try:
        win32job.AssignProcessToJobObject(job, handle)
    finally:
        handle.Close()
    return job


async def kill_tree(proc, job):
    if os.name == "nt":
        if proc.returncode is None:
            killer = await asyncio.create_subprocess_exec(
                str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                "/F", "/T", "/PID", str(proc.pid), stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            await killer.wait()
        if job is not None:
            job.Close()
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


async def finish_cleanup(future):
    # An explicit cancel and a deadline can arrive during the same teardown.
    # Keep ownership of the child until all its pipes and processes are closed.
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            continue
    return future.result()


async def run_process(argv, cwd, stdin=b"", on_line=None):
    binary = shutil.which(argv[0])
    if binary is None:
        raise FileNotFoundError(f"executable not found: {argv[0]}")
    argv = [binary, *argv[1:]]
    if os.name == "nt" and len(subprocess.list2cmdline(argv).encode("utf-16-le")) // 2 >= 8191:
        raise ValueError("command too long; pass prompt via stdin or {prompt_file}")
    if os.name == "nt" and Path(binary).suffix.lower() in {".cmd", ".bat"}:
        if any(any(c in arg for c in '"\r\n%!*^&|<>()') for arg in argv[1:]):
            raise ValueError("shell metacharacters in batch shim arguments; configure the .exe directly")
    create = asyncio.create_task(asyncio.create_subprocess_exec(
        *argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}, **group_options(),
    ))
    try:
        proc = await asyncio.shield(create)
    except asyncio.CancelledError:
        proc = await finish_cleanup(create)
        await finish_cleanup(asyncio.create_task(kill_tree(proc, None)))
        await finish_cleanup(asyncio.create_task(proc.communicate()))
        raise

    job = None
    stderr_tail = bytearray()
    output = bytearray()

    async def feed():
        try:
            proc.stdin.write(stdin)
            await proc.stdin.drain()
        except (ConnectionResetError, BrokenPipeError):
            pass
        finally:
            proc.stdin.close()

    async def read_stdout():
        pending = bytearray()
        while chunk := await proc.stdout.read(65536):
            if on_line is None:
                output.extend(chunk)
                continue
            parts = chunk.split(b"\n")
            pending.extend(parts[0])
            for part in parts[1:]:
                on_line(pending.decode("utf-8", "replace"))
                pending = bytearray(part)
        if pending:
            on_line(pending.decode("utf-8", "replace"))

    async def read_stderr():
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while chunk := await proc.stderr.read(65536):
            stderr_tail.extend(chunk)
            del stderr_tail[:-8192]
            sys.stderr.write(decoder.decode(chunk))
            sys.stderr.flush()
        sys.stderr.write(decoder.decode(b"", final=True))

    io = []
    try:
        if os.name == "nt":
            import pywintypes

            try:
                job = windows_job(proc.pid)
            except (OSError, pywintypes.error):
                # Short-lived CLIs can exit before OpenProcess. Some hosts
                # disallow nested jobs; taskkill remains the primary mechanism.
                pass
        io = [asyncio.create_task(coro()) for coro in (feed, read_stdout, read_stderr)]
        await asyncio.gather(*io)
        code = await proc.wait()
        if code:
            detail = stderr_tail.decode("utf-8", "replace").strip()
            raise RuntimeError(f"{Path(binary).name} exited {code}: {detail}")
        return output.decode("utf-8", "replace").replace("\r\n", "\n")
    except BaseException:
        await finish_cleanup(asyncio.create_task(cleanup_process(proc, job, io)))
        job = None
        raise
    finally:
        if job is not None:
            job.Close()


async def cleanup_process(proc, job, io):
    try:
        await kill_tree(proc, job)
    finally:
        for future in io:
            future.cancel()
        await asyncio.gather(*io, return_exceptions=True)
        # Drain residual pipe data so a pending process wait can complete.
        await asyncio.gather(proc.stdout.read(), proc.stderr.read())
        await proc.wait()
