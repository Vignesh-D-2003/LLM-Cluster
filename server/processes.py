"""Terminate only a subprocess tree started by this application."""
import os
import signal
import subprocess


def terminate_tree(child, timeout=10):
    if child.poll() is not None:
        return
    if os.name == 'nt':
        # Python terminate() alone leaves OCR/model descendants alive on Windows.
        import psutil
        try:
            parent = psutil.Process(child.pid)
            descendants = parent.children(recursive=True)
            for process in reversed(descendants):
                try:
                    process.terminate()
                except psutil.NoSuchProcess:
                    pass
            parent.terminate()
            psutil.wait_procs(descendants + [parent], timeout=timeout)
        except psutil.NoSuchProcess:
            pass
        try:
            child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        return
    try:
        os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        child.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.wait()
