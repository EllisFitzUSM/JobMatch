# JobMatch

A simple Python scraper that takes a jobs listing URL and exports jobs into CSV or TSV with:

- Job Title
- Company Name
- Technical Skills

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python3 src/job_scraper.py "https://example.com/careers/jobs" -o jobs.csv --format csv
```

Or TSV:

```bash
python3 src/job_scraper.py "https://example.com/careers/jobs" -o jobs.tsv --format tsv
```

Optional flags:

- `--company "Company Name"` fallback if company cannot be extracted
- `--max-jobs 100` limit number of jobs scraped

## Notes

- The scraper prioritizes structured `JobPosting` JSON-LD when available.
- If JSON-LD is not available, it follows likely job links and extracts fields heuristically.
- Some sites require JavaScript rendering or block scraping; those may not work with plain requests.
