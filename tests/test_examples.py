from pathlib import Path

from sitetailor.schemas.brand_brief import BrandBrief

EXAMPLE = Path(__file__).parents[1] / "examples" / "brief_pottery_studio.json"


def test_pottery_studio_example_loads():
    brief = BrandBrief.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))

    assert brief.company_name == "Clay Corner Pottery Studio"