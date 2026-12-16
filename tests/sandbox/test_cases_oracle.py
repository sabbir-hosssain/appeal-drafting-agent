"""The pinned x12sdk reads every generated 837P and 835 and agrees with our own objects."""

import sys
from pathlib import Path

import pytest

from appeals import tools
from sandbox.schema import Claim

sys.path.insert(0, str(Path(__file__).parent / "x12"))
import test_oracle as oracle  # noqa: E402

pytestmark = pytest.mark.oracle


@pytest.mark.parametrize("case_id", sorted(p.name for p in tools.CASES.iterdir()))
def test_the_oracle_agrees_on_both_files(case_id: str) -> None:
    folder = tools.CASES / case_id
    claim = Claim.model_validate_json((folder / "claim.json").read_text())
    assert oracle.oracle_837p_key_values((folder / "837p.edi").read_text()) == oracle.canonical_837p_key_values(claim)
    remit = tools.load_case(case_id).remit
    assert oracle.oracle_835_key_values((folder / "835.edi").read_text()) == oracle.canonical_835_key_values(remit)
