"""Tests for the safety checks before copying. Nothing is copied here."""

import pytest

from ingest import copy_to_host
from ingest.copy_to_host import check_hosts, read_settings
from ingest.db import choose_sslmode

LOCAL = {"PGHOST": "localhost"}
HOSTED = {"PGHOST": "example.neon.tech"}


def test_hosted_connections_are_encrypted():
    assert choose_sslmode("example.neon.tech") == "require"
    assert choose_sslmode("localhost") == "prefer"


def test_right_way_round_is_accepted():
    check_hosts(LOCAL, HOSTED)


@pytest.mark.parametrize("local, hosted", [(HOSTED, LOCAL), (LOCAL, LOCAL), (HOSTED, HOSTED)])
def test_mixed_up_files_stop_the_copy(local, hosted):
    with pytest.raises(SystemExit, match="must point to"):
        check_hosts(local, hosted)


def test_missing_settings_are_named(tmp_path, monkeypatch):
    (tmp_path / ".env.neon").write_text("PGHOST=example.neon.tech\nPGPASSWORD=private")
    monkeypatch.setattr(copy_to_host, "PROJECT_ROOT", tmp_path)
    with pytest.raises(SystemExit, match="PGPORT, PGDATABASE, PGUSER") as caught:
        read_settings(".env.neon")
    assert "private" not in str(caught.value)
