# JobMatch

A simple Python toolkit for:

- Scraping jobs from a listing URL into CSV/TSV
- Matching fake user SWE skills against jobs and computing a Skill Gap Score

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 1) Scrape Jobs

```bash
python3 src/job_scraper.py "https://example.com/careers/jobs"
```

Output columns:

- Job Title
- Company Name
- Technical Skills

Default output path:

- `scrapes/<websitename>_jobs.csv` (or `.tsv` if `--format tsv`)

Examples:

```bash
# Auto-name from website URL, saved to scrapes/
python3 src/job_scraper.py "https://careers.example.com/jobs"

# Custom filename (still saved under scrapes/ when no folder is specified)
python3 src/job_scraper.py "https://careers.example.com/jobs" -o march_export.csv

# Explicit full path override
python3 src/job_scraper.py "https://careers.example.com/jobs" -o scrapes/jobs.tsv --format tsv
```

## 2) Match Skills + Skill Gap Score

Create a skill file where each line is one fake user profile (comma-separated skills):

```text
python, sql, aws, docker
typescript, react, node.js, graphql
java, spring boot, microservices, kubernetes
```

A sample file is included at `data/skill.txt`.

Run matcher:

```bash
python3 src/skill_gap_matcher.py data/skill.txt scrapes/example_jobs.tsv
```

Default matcher output path:

- `matches/<jobs_file_prefix>_skill_matches.tsv` (or `.csv`)

`Skill Gap Score = matched_skills / required_skills`

Matcher output columns:

- User ID
- Job Title
- Company Name
- Required Skills
- Matched Skills
- Missing Skills
- Skill Gap Score

Useful flags:

- `--include-zero-match` include jobs where matched skills = 0
- `--min-score 0.4` only keep rows with score >= threshold

## Notes

- Scraper prioritizes structured `JobPosting` JSON-LD when available.
- If JSON-LD is absent, scraper uses job-link and HTML fallbacks.
- Some sites require JavaScript rendering or block scraping.
- Matcher accepts TSV or CSV job files (auto-detected).
- Keep `data/` for `skill.txt`; scraped jobs go in `scrapes/` and match results go in `matches/`.
