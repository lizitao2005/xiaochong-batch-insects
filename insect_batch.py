#!/usr/bin/env python3
"""Batch insect identification via quarryman.cn/insect (Xiaochong web UI)."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

API_URL = "https://quarryman.cn/insect"
SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".heic"}
ERRORS = {
    "1006": "wrong HTTP method on redirect",
    "1107": "image too small or too large",
    "1114": "upload failed",
    "1118": "invalid image",
    "111301": "remote image URL unreachable",
}


def session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": API_URL,
            "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
        }
    )
    return s


def list_images(path: Path, recursive: bool) -> list[Path]:
    if path.is_file():
        return [path]
    glob = "**/*" if recursive else "*"
    return sorted(
        p for p in path.glob(glob) if p.is_file() and p.suffix.lower() in SUPPORTED
    )


def parse_probability(text: str) -> float | None:
    try:
        return float(text.strip().replace("%", "")) / 100.0
    except ValueError:
        return None


def parse_table(table) -> list[dict[str, Any]]:
    rows = []
    for tr in table.select("tbody tr"):
        tds = tr.find_all("td")
        if len(tds) < 3:
            continue
        latin_parts = [i.get_text(strip=True) for i in tds[1].find_all("i")]
        rows.append(
            {
                "chinese_name": tds[0].get_text(strip=True),
                "latin_name": " ".join(latin_parts) or tds[1].get_text(strip=True),
                "probability": parse_probability(tds[2].get_text(strip=True)),
            }
        )
    return rows[:5]


def parse_html(html: str) -> dict[str, Any]:
    card = BeautifulSoup(html, "html.parser").select_one(".algo-output-results-card")
    if not card:
        return {"objects": [], "predictions": []}

    objects = []
    for panel in card.select('[id^="species-tabpanel"]'):
        m = re.search(r"species-tabpanel(\d+)", panel.get("id", ""))
        idx = int(m.group(1)) if m else len(objects)
        genus_p = card.select_one(f"#genus-tabpanel{idx}")
        family_p = card.select_one(f"#family-tabpanel{idx}")
        objects.append(
            {
                "object_index": idx,
                "species": parse_table(panel.find("table") or panel),
                "genus": parse_table(genus_p.find("table") or genus_p) if genus_p else [],
                "family": parse_table(family_p.find("table") or family_p) if family_p else [],
            }
        )
    return {"objects": objects, "predictions": objects[0]["species"] if objects else []}


def error_from_location(location: str) -> dict[str, str] | None:
    code = parse_qs(urlparse(location).query).get("error", [None])[0]
    if not code:
        return None
    return {"error_code": code, "error_message": ERRORS.get(code, f"error {code}")}


def identify(sess: requests.Session, image: Path, timeout: float = 120.0) -> dict[str, Any]:
    if image.suffix.lower() not in SUPPORTED:
        return {"ok": False, "file": str(image), "error": "unsupported format"}
    if image.stat().st_size > 20 * 1024 * 1024:
        return {"ok": False, "file": str(image), "error": "file exceeds 20MB"}

    mime = {"png": "image/png", "webp": "image/webp", "bmp": "image/bmp", "heic": "image/heic"}.get(
        image.suffix.lower().lstrip("."), "image/jpeg"
    )
    with image.open("rb") as f:
        resp = sess.post(
            API_URL,
            files={"image": (image.name, f, mime)},
            timeout=timeout,
            allow_redirects=False,
        )

    if resp.status_code not in (302, 303):
        return {"ok": False, "file": str(image), "error": f"HTTP {resp.status_code}"}

    location = resp.headers.get("Location", "")
    result_url = urljoin(API_URL, location)
    err = error_from_location(location)
    if err:
        return {"ok": False, "file": str(image), "result_url": result_url, **err}

    parsed = parse_html(sess.get(result_url, timeout=timeout).text)
    return {"ok": True, "file": str(image), "result_url": result_url, **parsed}


def rel_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def pct(prob: float | None) -> str:
    return f"{prob * 100:.2f}%" if prob is not None else ""


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def run_folder(
    input_dir: Path,
    output_dir: Path,
    *,
    recursive: bool = True,
    delay: float = 2.0,
) -> int:
    images = list_images(input_dir, recursive)
    if not images:
        print(f"No images found in {input_dir}", file=sys.stderr)
        return -1

    output_dir.mkdir(parents=True, exist_ok=True)
    root = input_dir if input_dir.is_dir() else input_dir.parent
    sess = session()
    try:
        sess.get(API_URL, timeout=30)
    except requests.RequestException as exc:
        print(f"Warning: warmup failed ({exc})", file=sys.stderr)

    results = []
    detail_rows = []
    summary_rows = []

    for i, img in enumerate(images):
        rel = rel_path(img, root)
        print(f"[{i + 1}/{len(images)}] {rel}")
        try:
            r = identify(sess, img)
        except requests.RequestException as exc:
            r = {"ok": False, "file": str(img), "error": str(exc)}
        results.append(r)

        if not r.get("ok"):
            summary_rows.append(
                {
                    "file": rel,
                    "ok": False,
                    "error": r.get("error_message") or r.get("error", ""),
                    "result_url": r.get("result_url", ""),
                }
            )
            detail_rows.append(summary_rows[-1])
            continue

        obj = (r.get("objects") or [{}])[0]
        sp, ge, fa = (
            (obj.get(k) or [{}])[0] for k in ("species", "genus", "family")
        )
        summary_rows.append(
            {
                "file": rel,
                "ok": True,
                "top1_species": sp.get("chinese_name", ""),
                "top1_species_latin": sp.get("latin_name", ""),
                "top1_species_prob": pct(sp.get("probability")),
                "top1_genus": ge.get("chinese_name", ""),
                "top1_genus_latin": ge.get("latin_name", ""),
                "top1_family": fa.get("chinese_name", ""),
                "top1_family_latin": fa.get("latin_name", ""),
                "result_url": r.get("result_url", ""),
            }
        )
        for level in ("species", "genus", "family"):
            for rank, pred in enumerate(obj.get(level, []), start=1):
                detail_rows.append(
                    {
                        "file": rel,
                        "ok": True,
                        "level": level,
                        "rank": rank,
                        "chinese_name": pred.get("chinese_name", ""),
                        "latin_name": pred.get("latin_name", ""),
                        "probability": pred.get("probability"),
                        "probability_pct": pct(pred.get("probability")),
                        "result_url": r.get("result_url", ""),
                    }
                )

        if i + 1 < len(images) and delay > 0:
            time.sleep(delay)

    (output_dir / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_csv(
        output_dir / "summary.csv",
        summary_rows,
        [
            "file",
            "ok",
            "top1_species",
            "top1_species_latin",
            "top1_species_prob",
            "top1_genus",
            "top1_genus_latin",
            "top1_family",
            "top1_family_latin",
            "error",
            "result_url",
        ],
    )
    write_csv(
        output_dir / "detail.csv",
        detail_rows,
        [
            "file",
            "ok",
            "level",
            "rank",
            "chinese_name",
            "latin_name",
            "probability",
            "probability_pct",
            "error",
            "result_url",
        ],
    )

    ok = sum(1 for r in results if r.get("ok"))
    print(f"Done: {ok}/{len(results)} succeeded -> {output_dir}")
    return ok


def main() -> int:
    p = argparse.ArgumentParser(description="Batch insect ID via quarryman.cn/insect")
    p.add_argument("input", type=Path, help="Image file or folder")
    p.add_argument("-o", "--output", type=Path, required=True, help="Output directory")
    p.add_argument("-r", "--recursive", action="store_true", help="Scan subfolders")
    p.add_argument("--delay", type=float, default=2.0, help="Seconds between uploads")
    p.add_argument(
        "--all-subfolders",
        action="store_true",
        help="Process each subfolder under input; writes output/<subfolder>/",
    )
    p.add_argument("--exclude", nargs="*", default=[], help="Subfolders to skip with --all-subfolders")
    args = p.parse_args()

    if args.all_subfolders:
        exclude = set(args.exclude)
        folders = sorted(
            d for d in args.input.iterdir() if d.is_dir() and d.name not in exclude
        )
        if not folders:
            print(f"No subfolders in {args.input}", file=sys.stderr)
            return 1
        total = 0
        count = 0
        for folder in folders:
            print(f"\n=== {folder.name} ===")
            ok = run_folder(
                folder,
                args.output / folder.name,
                recursive=args.recursive,
                delay=args.delay,
            )
            if ok < 0:
                return 1
            total += ok
            count += len(list_images(folder, args.recursive))
        print(f"\nAll done: {total}/{count} succeeded")
        return 0 if total else 1

    ok = run_folder(args.input, args.output, recursive=args.recursive, delay=args.delay)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
