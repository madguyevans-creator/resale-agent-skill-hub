#!/usr/bin/env python3
"""broker-recognize: Photo → structured product info (Step 1).

Provides the structured vision analysis prompt and output schema.
Within Claude Code, vision analysis happens natively — this script
supplies the prompt template and parses the response.

Standalone: python3 recognize.py --image photo.jpg --api
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field, asdict

ANALYSIS_PROMPT = """Analyze this product photo for C2C resale listing. Output JSON:

{
  "brand": "品牌",
  "product_name": "品名, e.g. 'Leather Crossbody Bag'",
  "model": "型号 or 'Unidentifiable'",
  "category_path": "品类路径, e.g. 'Electronics > Audio > Headphones'",
  "condition_grade": "A/B/C/D/E",
  "condition_detail": "Specific observations. Note EVERY visible flaw honestly.",
  "material": "材质",
  "color": "颜色",
  "size": "尺寸 if discernible",
  "notable_features": ["2-5 selling points"],
  "flaws": ["visible flaws, empty list if none"],
  "estimated_original_retail": "estimated price range or 'Unknown'",
  "confidence_notes": "note uncertain fields"
}

Condition scale:
A = Like New, no visible wear
B = Excellent, minor signs of use
C = Good, visible wear but fully functional
D = Fair, noticeable wear/flaws
E = For Parts, significant damage

CRITICAL: Be honest about flaws. Trust is the foundation of C2C resale."""


@dataclass
class ProductInfo:
    brand: str = ""
    product_name: str = ""
    model: str = ""
    category_path: str = ""
    condition_grade: str = ""
    condition_detail: str = ""
    material: str = ""
    color: str = ""
    size: str = ""
    notable_features: list[str] = field(default_factory=list)
    flaws: list[str] = field(default_factory=list)
    estimated_original_retail: str = ""
    confidence_notes: str = ""


def parse_response(text: str) -> ProductInfo:
    content = text.strip()
    for delimiter in ["```json", "```"]:
        if delimiter in content:
            s = content.index(delimiter) + len(delimiter)
            e = content.index("```", s) if "```" in content[s:] else len(content)
            content = content[s:e].strip()
            break
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        import re
        m = re.search(r'\{.*\}', content, re.DOTALL)
        data = json.loads(m.group()) if m else {}
    return ProductInfo(**{k: v for k, v in data.items() if k in ProductInfo.__dataclass_fields__})


def format_card(p: ProductInfo) -> str:
    grade_labels = {"A": "Like New", "B": "Excellent", "C": "Good", "D": "Fair", "E": "For Parts"}
    lines = [
        "## 📦 Product Recognition",
        "",
        f"| Field | Value |",
        f"|-------|-------|",
        f"| Brand | {p.brand} |",
        f"| Product | {p.product_name} |",
        f"| Model | {p.model} |",
        f"| Category | {p.category_path} |",
        f"| Condition | Grade {p.condition_grade} ({grade_labels.get(p.condition_grade, '')}) — {p.condition_detail} |",
        f"| Material | {p.material} |",
        f"| Color | {p.color} |",
        f"| Size | {p.size} |",
    ]
    if p.estimated_original_retail:
        lines.append(f"| Orig. Retail | {p.estimated_original_retail} |")
    if p.notable_features:
        lines.extend(["", "### ✨ Features"] + [f"- {f}" for f in p.notable_features])
    if p.flaws:
        lines.extend(["", "### ⚠️ Flaws"] + [f"- {f}" for f in p.flaws])
    if p.confidence_notes:
        lines.append(f"\n*{p.confidence_notes}*")
    lines.extend(["", "---", "Correct? Reply with edits or **confirm**."])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="broker-recognize — Step 1: Photo → Product Info")
    p.add_argument("--image", help="Path to product photo")
    p.add_argument("--api", action="store_true", help="Use Anthropic API directly")
    p.add_argument("--output", default="markdown", choices=["json", "markdown"])
    args = p.parse_args()

    if args.image:
        import base64
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            print(json.dumps({"error": "Set ANTHROPIC_API_KEY"}))
            sys.exit(1)
        from anthropic import Anthropic
        with open(args.image, "rb") as f:
            img = base64.b64encode(f.read()).decode()
        ext = os.path.splitext(args.image)[1].lower()
        mt = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}.get(ext, "image/jpeg")
        resp = Anthropic(api_key=api_key).messages.create(
            model="claude-sonnet-4-6", max_tokens=2000,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": mt, "data": img}},
                {"type": "text", "text": ANALYSIS_PROMPT}
            ]}]
        )
        product = parse_response(resp.content[0].text)
        if args.output == "json":
            print(json.dumps(asdict(product), indent=2, ensure_ascii=False))
        else:
            print(format_card(product))
    else:
        print(json.dumps({"status": "ready", "analysis_prompt": ANALYSIS_PROMPT,
                          "output_schema": list(ProductInfo.__dataclass_fields__.keys())},
                         indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
