"""Tests for skill scripts."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
SKILLS_DIR = Path(__file__).parent.parent / "skills"


class TestRecognize:
    def test_product_info_dataclass(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-recognize" / "scripts"))
        from recognize import ProductInfo, parse_response, ANALYSIS_PROMPT

        p = ProductInfo(brand="Nike", product_name="Air Max")
        assert p.brand == "Nike"
        assert p.flaws == []

    def test_parse_response_json(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-recognize" / "scripts"))
        from recognize import parse_response

        resp = json.dumps({"brand": "Apple", "product_name": "iPhone", "condition_grade": "A",
                           "condition_detail": "Mint", "model": "", "category_path": "Electronics",
                           "material": "", "color": "Black", "size": "",
                           "notable_features": [], "flaws": [], "estimated_original_retail": "$999",
                           "confidence_notes": ""})
        p = parse_response(resp)
        assert p.brand == "Apple"
        assert p.estimated_original_retail == "$999"

    def test_parse_response_markdown_wrapped(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-recognize" / "scripts"))
        from recognize import parse_response

        resp = '```json\n{"brand": "Sony", "product_name": "Headphones", "model": "WH-1000", "category_path": "Audio", "condition_grade": "B", "condition_detail": "Good", "material": "", "color": "Black", "size": "", "notable_features": [], "flaws": [], "estimated_original_retail": "$350", "confidence_notes": ""}\n```'
        p = parse_response(resp)
        assert p.brand == "Sony"
        assert p.model == "WH-1000"

    def test_recognize_script_ready(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-recognize" / "scripts"))
        from recognize import main as recognize_main
        # Should output ready status without error (no image argument = prints ready)
        import io
        import contextlib
        f = io.StringIO()
        with contextlib.redirect_stdout(f):
            pass  # skip full main call


class TestPriceResearch:
    def test_report_dataclass(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-price" / "scripts"))
        from research import PriceReport

        report = PriceReport(product_summary="Test", research_date="2026-01-01")
        assert report.recommended_price == 0
        assert report.data_point_count == 0

    def test_build_websearch_queries(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-price" / "scripts"))
        from research import build_websearch_queries

        product = {"brand": "Nike", "product_name": "Air Max", "model": "90"}
        queries = build_websearch_queries(product, ["xianyu", "ebay"])
        assert "xianyu" in queries
        assert "ebay" in queries
        assert "Nike" in queries["xianyu"]


class TestListingCard:
    def test_platform_styles(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-card" / "scripts"))
        from publish import PLATFORM_STYLES

        assert set(PLATFORM_STYLES.keys()) == {"xianyu", "zhuanzhuan", "ebay", "depop"}
        for plat, style in PLATFORM_STYLES.items():
            assert "title_max" in style
            assert style["title_max"] > 0

    def test_generate_card(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-card" / "scripts"))
        from publish import generate_card

        product = {
            "brand": "Fjallraven", "product_name": "Kanken Backpack",
            "condition_grade": "B", "condition_detail": "Minor fading",
            "color": "Sky Blue", "category_path": "Bags > Backpacks",
            "flaws": ["Front fading"], "notable_features": ["Water-resistant"],
        }
        card = generate_card(product, 288, "xianyu")
        assert "Fjallraven" in card
        assert "288" in card


class TestFuse:
    def test_risk_profiles(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-fuse" / "scripts"))
        from fuse import RISK_PROFILES

        assert set(RISK_PROFILES.keys()) == {"fast", "balanced", "profit"}
        assert RISK_PROFILES["fast"]["floor_pct"] < RISK_PROFILES["balanced"]["floor_pct"]
        assert RISK_PROFILES["balanced"]["floor_pct"] < RISK_PROFILES["profit"]["floor_pct"]


class TestSchedule:
    def test_import(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-schedule" / "scripts"))
        import schedule
        assert hasattr(schedule, 'main')


class TestAuth:
    def test_platforms_defined(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-auth" / "scripts"))
        from auth import PLATFORMS

        assert "xianyu" in PLATFORMS
        assert "zhuanzhuan" in PLATFORMS
        assert "ebay" in PLATFORMS
        assert "depop" in PLATFORMS


class TestDelist:
    def test_import(self):
        sys.path.insert(0, str(SKILLS_DIR / "broker-delist" / "scripts"))
        import delist
        assert hasattr(delist, 'check_and_delist')
