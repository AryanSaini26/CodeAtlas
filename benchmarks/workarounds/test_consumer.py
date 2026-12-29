"""Synthetic consumer. Two jobs share a scratch directory on one worker."""

import pytest


@pytest.mark.xdist_group("shared-scratch")
@pytest.mark.parametrize("job", [1, 2])
def test_same_owner(tmp_path_factory, worker_id, job):
    root = tmp_path_factory.getbasetemp().parent
    owner = root / "scratch-owner"
    try:
        with owner.open("x", encoding="utf-8") as f:
            f.write(worker_id)
    except FileExistsError:
        assert owner.read_text(encoding="utf-8") == worker_id
