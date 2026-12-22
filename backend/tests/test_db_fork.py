"""RQ forks a work-horse per job. A child that reuses a pooled connection inherited from the
parent shares one Postgres session with it (seen in production as
`DuplicatePreparedStatement: prepared statement "_pg3_0" already exists`)."""
import os

import pytest
from sqlalchemy import text

from app import db


def _backend_pid() -> int:
    with db.engine().connect() as c:
        return c.execute(text("select pg_backend_pid()")).scalar_one()


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
def test_forked_child_never_reuses_parent_connection():
    try:
        parent = _backend_pid()  # leaves one connection idle in the parent's pool
    except Exception:
        pytest.skip("no database")
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        try:
            os.write(w, str(_backend_pid()).encode())
        finally:
            os._exit(0)
    os.close(w)
    os.waitpid(pid, 0)
    child = int(os.read(r, 32) or b"0")
    os.close(r)
    assert child and child != parent
    assert _backend_pid() == parent  # the parent keeps its own connection
