"""Repository regression tests, importable by the Makefile validation targets."""
import sys

# Pipelines print status marks such as "✓". On Windows a piped or redirected
# stdout is cp1252, so those prints raised UnicodeEncodeError and failed tests
# that pass on Linux (UTF-8). Match Linux for the streams only; file reads still
# have to pass encoding="utf-8" themselves.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure") and (_stream.encoding or "").lower().replace("-", "") != "utf8":
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")

# JEG-1840: render tests serve dist/ from Python socketserver servers (the shared tests/_dist_server.serve and about 77
# modules with their own). The default listen backlog is 5. A page opens a burst of script connections, and when the
# accept thread falls behind, macOS resets the overflow (ERR_CONNECTION_RESET); that script never loads and the test
# times out on whatever it does ("The value engine did not load"). Every test runs as tests.<module>, so this package
# import sets the backlog for all of them. 128 is the macOS cap (kern.ipc.somaxconn).
import socketserver as _socketserver

_socketserver.TCPServer.request_queue_size = 128
