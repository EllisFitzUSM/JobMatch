#!/usr/bin/env python3
import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Set
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

SKILL_KEYWORDS = {
    "python",
    "java",
    "javascript",
    "typescript",
    "c",
    "c++",
    "c#",
    "go",
    "golang",
    "rust",
    "ruby",
    "php",
    "swift",
    "kotlin",
    "scala",
    "r",
    "sql",
    "mysql",
    "postgresql",
    "mongodb",
    "redis",
    "snowflake",
    "spark",
    "hadoop",
    "pandas",
    "numpy",
    "scikit-learn",
    "tensorflow",
    "pytorch",
    "keras",
    "docker",
    "kubernetes",
    "terraform",
    "ansible",
    "jenkins",
    "git",
    "github",
    "gitlab",
    "ci/cd",
    "linux",
    "aws",
    "azure",
    "gcp",
    "node.js",
    "nodejs",
    "react",
    "angular",
    "vue",
    "next.js",
    "nextjs",
    "django",
    "flask",
    "fastapi",
    "spring",
    "spring boot",
    ".net",
    "dotnet",
    "graphql",
    "rest",
    "microservices",
    "airflow",
    "tableau",
    "power bi",
}

JOB_LINK_HINTS = {
    "job",
    "jobs",
    "career",
    "careers",
    "position",
    "vacancy",
    "opportunity",
    "opening",
    "requisition",
}


@dataclass
class JobRow:
    job_title: str
    company_name: str
    technical_skills: str


class ScrapeError(Exception):
    pass


def fetch_html(url: str, timeout: int = 20) -> str:
    resp = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.text


def safe_json_loads(raw: str):
    try:
        return json.loads(raw)
    except Exception:
        return None


def iter_jsonld_objects(soup: BeautifulSoup) -> Iterable[dict]:
    scripts = soup.find_all("script", {"type": "application/ld+json"})
    for script in scripts:
        if not script.string:
            continue
        data = safe_json_loads(script.string)
        if data is None:
            continue

        if isinstance(data, dict):
            if "@graph" in data and isinstance(data["@graph"], list):
                for obj in data["@graph"]:
                    if isinstance(obj, dict):
                        yield obj
            yield data

        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    yield item


def jsonld_is_job(obj: dict) -> bool:
    t = obj.get("@type")
    if isinstance(t, list):
        return any(str(v).lower() == "jobposting" for v in t)
    return str(t).lower() == "jobposting"


def normalize_company(hiring_org) -> str:
    if isinstance(hiring_org, dict):
        return str(hiring_org.get("name", "")).strip()
    if isinstance(hiring_org, str):
        return hiring_org.strip()
    return ""


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def strip_html(raw: str) -> str:
    return normalize_text(BeautifulSoup(raw or "", "lxml").get_text(" ", strip=True))


def extract_skills(text: str) -> List[str]:
    text_l = f" {text.lower()} "
    found: Set[str] = set()

    for skill in SKILL_KEYWORDS:
        token = skill.lower()
        if token in {"c", "r"}:
            if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text_l):
                found.add(skill)
            continue

        if token in text_l:
            found.add(skill)
            continue

        compact = token.replace(".", "")
        if compact != token and compact in text_l.replace(".", ""):
            found.add(skill)

    return sorted(found)


def extract_job_links(list_url: str, soup: BeautifulSoup, limit: int) -> List[str]:
    links: List[str] = []
    seen: Set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = normalize_text(a.get_text(" ", strip=True)).lower()
        full = urljoin(list_url, href)

        parsed = urlparse(full)
        if parsed.scheme not in {"http", "https"}:
            continue

        path = parsed.path.lower()
        looks_like_job = any(h in path for h in JOB_LINK_HINTS) or any(
            h in text for h in JOB_LINK_HINTS
        )
        if not looks_like_job:
            continue

        canonical = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        if canonical in seen:
            continue

        seen.add(canonical)
        links.append(full)

        if len(links) >= limit:
            break

    return links


def extract_single_job(url: str, fallback_company: str = "") -> Optional[JobRow]:
    try:
        html = fetch_html(url)
    except Exception:
        return None

    soup = BeautifulSoup(html, "lxml")

    for obj in iter_jsonld_objects(soup):
        if not jsonld_is_job(obj):
            continue

        title = normalize_text(str(obj.get("title", "")))
        company = normalize_company(obj.get("hiringOrganization")) or fallback_company

        description = obj.get("description", "")
        if isinstance(description, str):
            description_text = strip_html(description)
        else:
            description_text = ""

        skills = extract_skills(description_text)

        if title:
            return JobRow(
                job_title=title,
                company_name=company or "Unknown",
                technical_skills=", ".join(skills),
            )

    title_tag = soup.find(["h1", "h2"])
    title = normalize_text(title_tag.get_text(" ", strip=True)) if title_tag else ""

    company = ""
    company_meta = soup.find("meta", attrs={"property": "og:site_name"})
    if company_meta and company_meta.get("content"):
        company = normalize_text(company_meta["content"])
    if not company:
        company = fallback_company or "Unknown"

    body = normalize_text(soup.get_text(" ", strip=True))
    skills = extract_skills(body)

    if not title:
        return None

    return JobRow(
        job_title=title,
        company_name=company,
        technical_skills=", ".join(skills),
    )


def scrape_listing_page(list_url: str, company_hint: str, max_jobs: int) -> List[JobRow]:
    html = fetch_html(list_url)
    soup = BeautifulSoup(html, "lxml")

    rows: List[JobRow] = []

    for obj in iter_jsonld_objects(soup):
        if not jsonld_is_job(obj):
            continue

        title = normalize_text(str(obj.get("title", "")))
        company = normalize_company(obj.get("hiringOrganization")) or company_hint

        description = obj.get("description", "")
        description_text = strip_html(description) if isinstance(description, str) else ""

        skills = extract_skills(description_text)

        if title:
            rows.append(
                JobRow(
                    job_title=title,
                    company_name=company or "Unknown",
                    technical_skills=", ".join(skills),
                )
            )

    if rows:
        return rows[:max_jobs]

    job_links = extract_job_links(list_url, soup, max_jobs)
    for link in job_links:
        row = extract_single_job(link, fallback_company=company_hint)
        if row:
            rows.append(row)

    return rows


def write_rows(rows: List[JobRow], output_path: str, fmt: str) -> None:
    delimiter = "\t" if fmt == "tsv" else ","

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(["Job Title", "Company Name", "Technical Skills"])
        for row in rows:
            writer.writerow([row.job_title, row.company_name, row.technical_skills])


def derive_site_name(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not host:
        return "website"

    parts = [p for p in host.split(".") if p and p != "www"]
    if not parts:
        return "website"
    if len(parts) == 1:
        base = parts[0]
    else:
        # Heuristic for common second-level TLDs like co.uk / com.au.
        suffix2 = ".".join(parts[-2:])
        if suffix2 in {"co.uk", "com.au", "co.in"} and len(parts) >= 3:
            base = parts[-3]
        else:
            base = parts[-2]

    slug = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return slug or "website"


def resolve_output_path(url: str, output_arg: str, fmt: str) -> Path:
    scrapes_dir = Path("scrapes")

    if not output_arg:
        filename = f"{derive_site_name(url)}_jobs.{fmt}"
        output_path = scrapes_dir / filename
    else:
        output_path = Path(output_arg)
        # Keep ad-hoc filenames grouped under scrapes/.
        if output_path.parent == Path("."):
            output_path = scrapes_dir / output_path
        if output_path.suffix == "":
            output_path = output_path.with_suffix(f".{fmt}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Scrape jobs from a listing URL into CSV/TSV."
    )
    p.add_argument("url", help="Jobs listing URL")
    p.add_argument(
        "-o",
        "--output",
        default="",
        help=(
            "Output file path. If omitted, saves to scrapes/<websitename>_jobs.<format>. "
            "If a bare filename is given, it is saved under scrapes/."
        ),
    )
    p.add_argument(
        "--format",
        choices=["csv", "tsv"],
        default="csv",
        help="Output format",
    )
    p.add_argument(
        "--company",
        default="",
        help="Optional company name hint if it can't be extracted",
    )
    p.add_argument(
        "--max-jobs",
        type=int,
        default=50,
        help="Maximum jobs to scrape (default: 50)",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    output_path = resolve_output_path(args.url, args.output, args.format)

    try:
        rows = scrape_listing_page(args.url, args.company, args.max_jobs)
    except requests.HTTPError as e:
        print(f"HTTP error while fetching listing page: {e}", file=sys.stderr)
        return 1
    except requests.RequestException as e:
        print(f"Network error while fetching listing page: {e}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        return 1

    if not rows:
        print("No jobs found. The page may require JavaScript rendering or blocks scraping.")
        return 2

    write_rows(rows, str(output_path), args.format)
    print(f"Saved {len(rows)} jobs to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
