import pytest

from app.core.dependencies import get_current_user
from app.core.exceptions import AppError
from app.services.ingredient_compatibility import IngredientCompatibilityService


def test_ingredient_listing_and_case_insensitive_alias_search(client):
    listed = client.get("/api/ingredients")
    searched = client.get("/api/ingredients/search?q=ReTiNoL")

    assert listed.status_code == 200
    assert listed.json()["count"] == 11
    assert searched.status_code == 200
    assert [item["id"] for item in searched.json()["ingredients"]] == ["retinol"]


def test_ingredient_details_include_source_references(client):
    response = client.get("/api/ingredients/glycolic_acid")

    assert response.status_code == 200
    assert response.json()["name"] == "Glycolic acid"
    assert any("clevelandclinic.org/glycolic-acid" in url for url in response.json()["source_urls"])


def test_unknown_ingredient_details_return_404(client):
    response = client.get("/api/ingredients/not-an-ingredient")

    assert response.status_code == 404
    assert response.json()["error"] == "ingredient_not_found"


def test_compatibility_check_reports_source_backed_cautious_introduction(client):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {"_id": "user-1"}

    try:
        response = client.post(
            "/api/ingredients/check",
            json={"ingredients": ["glycolic_acid", "retinol"]},
        )
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 200
    result = response.json()
    assert result["knowledge_base_version"] == "1.1.0"
    assert result["overall_assessment"] == "use_caution"
    assert result["pair_assessments"][0]["category"] == "careful_introduction"
    assert result["pair_assessments"][0]["source_urls"]


def test_multiple_selected_ingredients_get_every_pair_assessed():
    result = IngredientCompatibilityService().check(
        ["glycolic_acid", "retinol", "salicylic_acid"]
    )

    assert len(result.pair_assessments) == 3
    assert [pair.category for pair in result.pair_assessments] == [
        "careful_introduction",
        "careful_introduction",
        "evidence_limited",
    ]


def test_unlisted_pair_is_evidence_limited_and_deterministic():
    service = IngredientCompatibilityService()
    first = service.check(["niacinamide", "ceramides"]).model_dump()
    second = service.check(["niacinamide", "ceramides"]).model_dump()

    assert first == second
    assert first["overall_assessment"] == "evidence_limited"
    assert first["pair_assessments"][0]["category"] == "evidence_limited"


@pytest.mark.parametrize(
    ("ingredients", "expected_error"),
    [
        (["niacinamide", "unknown"], "unknown_ingredient"),
        (["vitamin c", "L-ascorbic acid"], "duplicate_ingredient"),
    ],
)
def test_check_rejects_unknown_and_duplicate_canonical_ingredients(
    ingredients,
    expected_error,
):
    with pytest.raises(AppError) as exc:
        IngredientCompatibilityService().check(ingredients)

    assert getattr(exc.value, "code", None) == expected_error


@pytest.mark.parametrize(
    "payload",
    [
        {"ingredients": []},
        {"ingredients": ["niacinamide"]},
        {"ingredients": ["niacinamide"] * 11},
        {"ingredients": ["niacinamide", "ceramides"], "user_id": "someone-else"},
    ],
)
def test_invalid_compatibility_payloads_return_422(client, payload):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {"_id": "user-1"}

    try:
        response = client.post("/api/ingredients/check", json=payload)
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 422


def test_blank_search_query_returns_422(client):
    response = client.get("/api/ingredients/search?q=%20")

    assert response.status_code == 422


@pytest.mark.parametrize("restriction_field", ["allergies", "ingredient_restrictions"])
def test_restrictions_and_sensitive_profile_are_applied_to_authenticated_user(
    client,
    restriction_field,
):
    profile = {
        "_id": "user-1",
        "skin_type": "sensitive",
        "allergies": [],
        "ingredient_restrictions": [],
    }
    profile[restriction_field] = ["retinoid"]
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: profile

    try:
        response = client.post(
            "/api/ingredients/check",
            json={"ingredients": ["retinol", "niacinamide"]},
        )
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 200
    result = response.json()
    assert result["overall_assessment"] == "user_restriction"
    assert result["selected_ingredients"][0]["user_restricted"] is True
    assert result["profile_skin_type"] == "sensitive"
    assert any(
        warning["category"] == "sensitive_skin"
        for warning in result["irritation_concerns"]
    )
    assert any(
        warning["category"] == "profile"
        for warning in result["irritation_concerns"]
    )


def test_missing_profile_fields_are_not_invented(client):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides[get_current_user] = lambda: {"_id": "user-1"}

    try:
        response = client.post(
            "/api/ingredients/check",
            json={"ingredients": ["niacinamide", "hyaluronic_acid"]},
        )
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 200
    assert response.json()["profile_skin_type"] is None


def test_compatibility_check_requires_authentication(client):
    previous_overrides = dict(client.app.dependency_overrides)
    client.app.dependency_overrides.pop(get_current_user, None)

    try:
        response = client.post(
            "/api/ingredients/check",
            json={"ingredients": ["niacinamide", "ceramides"]},
        )
    finally:
        client.app.dependency_overrides.clear()
        client.app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 401
