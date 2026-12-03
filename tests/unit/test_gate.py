from copy import deepcopy
from itertools import product

import pytest
from pydantic import ValidationError

from passport.passport_.gate import check_file, gate
from passport.passport_.schema import Passport


def test_public_declared_api_passes(declared_passport):
    assert gate(Passport.model_validate(declared_passport)) == []


@pytest.mark.parametrize(
    "public,access,mnpi,personal,license,terms",
    list(
        product(
            [True, False],
            ["public_api", "file_download", "scrape", "vendor", "other"],
            ["none_declared", "unknown", "flagged"],
            [True, False],
            ["CC0-1.0", None],
            ["https://example.org/terms", None],
        )
    ),
)
def test_review_truth_table(declared_passport, public, access, mnpi, personal, license, terms):
    data = deepcopy(declared_passport)
    data["source"].update(
        public=public, access=access, personal_data=personal, license=license, terms_url=terms
    )
    data["risk_flags"]["mnpi_risk"] = mnpi
    data["collection"].update(user_agent_declared=True, rate_limit_respected=True)
    requires = (
        not public
        or access in {"scrape", "vendor", "other"}
        or mnpi != "none_declared"
        or personal
        or license is None
        or terms is None
    )
    assert bool(gate(Passport.model_validate(data))) == requires
    data["review"].update(reviewer="Reviewer", reviewed_at="2026-11-30T13:00:00Z")
    assert gate(Passport.model_validate(data)) == []


@pytest.mark.parametrize(
    "section,key,value,code",
    [
        ("declaration", "declared_by", None, "declaration_required"),
        ("declaration", "declared_at", None, "declaration_required"),
        ("review", "reviewer", " analyst ", "separate_reviewer"),
        ("review", "reviewed_at", "2026-11-29T00:00:00Z", "review_order"),
    ],
)
def test_invalid_attestations(declared_passport, section, key, value, code):
    declared_passport["review"].update(reviewer="Reviewer", reviewed_at="2026-11-30T13:00:00Z")
    declared_passport[section][key] = value
    assert code in {f.code for f in gate(Passport.model_validate(declared_passport))}


@pytest.mark.parametrize(
    "key,code",
    [
        ("user_agent_declared", "user_agent_required"),
        ("rate_limit_respected", "rate_limit_required"),
    ],
)
def test_scraping_requires_attestations(declared_passport, key, code):
    declared_passport["source"]["access"] = "scrape"
    declared_passport["collection"].update(user_agent_declared=True, rate_limit_respected=True)
    declared_passport["collection"][key] = False
    assert code in {f.code for f in gate(Passport.model_validate(declared_passport))}


def test_incomplete_review_blocks(declared_passport):
    declared_passport["review"]["reviewer"] = "Reviewer"
    assert "incomplete_review" in {f.code for f in gate(Passport.model_validate(declared_passport))}


@pytest.mark.parametrize("change", ["missing", "typo", "naive", "boolean"])
def test_malformed_contract(declared_passport, change):
    if change == "missing":
        del declared_passport["source"]["personal_data"]
    elif change == "typo":
        declared_passport["source"]["personal_dtaa"] = False
    elif change == "naive":
        declared_passport["declaration"]["declared_at"] = "2026-11-30T12:00:00"
    else:
        declared_passport["source"]["public"] = "false"
    with pytest.raises(ValidationError):
        Passport.model_validate(declared_passport)


@pytest.mark.parametrize("content", ["[broken", "null", "source: {}", "- a"])
def test_invalid_file_blocks(tmp_path, content):
    path = tmp_path / "bad.yaml"
    path.write_text(content)
    assert check_file(path)[0].code == "invalid_passport"
