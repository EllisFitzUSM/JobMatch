#!/usr/bin/env python3
import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Sequence, Set, Tuple


@dataclass
class UserSkills:
    user_id: str
    skills: Set[str]


@dataclass
class Job:
    job_title: str
    company_name: str
    required_skills: Set[str]


def normalize_skill(skill: str) -> str:
    return re.sub(r"\s+", " ", skill.strip().lower())


def split_skills(raw: str) -> Set[str]:
    if not raw:
        return set()

    parts = re.split(r"[,;|]", raw)
    return {normalize_skill(p) for p in parts if normalize_skill(p)}


def load_user_skills(path: Path) -> List[UserSkills]:
    users: List[UserSkills] = []
    with path.open("r", encoding="utf-8") as f:
        for idx, line in enumerate(f, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue

            # Supports both formats:
            # 1) "skill1, skill2, skill3"
            # 2) "user_id\tskill1, skill2, skill3"
            if "\t" in line:
                user_id_raw, skills_raw = line.split("\t", 1)
                user_id = user_id_raw.strip() or f"user_{idx}"
            else:
                user_id = f"user_{idx}"
                skills_raw = line

            skills = split_skills(skills_raw)
            if skills:
                users.append(UserSkills(user_id=user_id, skills=skills))

    return users


def sniff_delimiter(header_line: str) -> str:
    if "\t" in header_line:
        return "\t"
    return ","


def find_column(fieldnames: Sequence[str], target: str) -> str:
    normalized = {name.strip().lower(): name for name in fieldnames if name}
    if target in normalized:
        return normalized[target]
    raise ValueError(f"Required column missing: {target}")


def load_jobs(path: Path) -> List[Job]:
    with path.open("r", encoding="utf-8", newline="") as f:
        first = f.readline()
        if not first:
            return []
        delimiter = sniff_delimiter(first)
        f.seek(0)

        reader = csv.DictReader(f, delimiter=delimiter)
        if not reader.fieldnames:
            return []

        title_col = find_column(reader.fieldnames, "job title")
        company_col = find_column(reader.fieldnames, "company name")
        skills_col = find_column(reader.fieldnames, "technical skills")

        jobs: List[Job] = []
        for row in reader:
            title = (row.get(title_col) or "").strip()
            company = (row.get(company_col) or "").strip()
            skills = split_skills(row.get(skills_col) or "")
            if not title:
                continue
            jobs.append(Job(job_title=title, company_name=company, required_skills=skills))

    return jobs


def score_user_for_job(user: UserSkills, job: Job) -> Tuple[Set[str], Set[str], float]:
    matched = user.skills & job.required_skills
    missing = job.required_skills - user.skills

    required_count = len(job.required_skills)
    if required_count == 0:
        score = 0.0
    else:
        score = len(matched) / required_count

    return matched, missing, score


def write_results(
    output_path: Path,
    rows: List[Tuple[str, Job, Set[str], Set[str], float]],
    output_format: str,
) -> None:
    delimiter = "\t" if output_format == "tsv" else ","
    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=delimiter)
        writer.writerow(
            [
                "User ID",
                "Job Title",
                "Company Name",
                "Required Skills",
                "Matched Skills",
                "Missing Skills",
                "Skill Gap Score",
            ]
        )

        for user_id, job, matched, missing, score in rows:
            writer.writerow(
                [
                    user_id,
                    job.job_title,
                    job.company_name,
                    ", ".join(sorted(job.required_skills)),
                    ", ".join(sorted(matched)),
                    ", ".join(sorted(missing)),
                    f"{score:.3f}",
                ]
            )


def derive_output_path(jobs_file: str, output_arg: str, output_format: str) -> Path:
    matches_dir = Path("matches")

    if not output_arg:
        jobs_stem = Path(jobs_file).stem
        if jobs_stem.endswith("_jobs"):
            base = jobs_stem[: -len("_jobs")]
        else:
            base = jobs_stem
        base = base or "jobs"
        output_path = matches_dir / f"{base}_skill_matches.{output_format}"
    else:
        output_path = Path(output_arg)
        if output_path.parent == Path("."):
            output_path = matches_dir / output_path
        if output_path.suffix == "":
            output_path = output_path.with_suffix(f".{output_format}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    return output_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Match user skills against job technical skills and compute Skill Gap Score "
            "(matched/required)."
        )
    )
    parser.add_argument("skills_file", help="Path to skill.txt")
    parser.add_argument("jobs_file", help="Path to jobs TSV/CSV")
    parser.add_argument(
        "-o",
        "--output",
        default="",
        help=(
            "Output file path. If omitted, saves to "
            "matches/<jobs_file_prefix>_skill_matches.<format>. "
            "If a bare filename is given, it is saved under matches/."
        ),
    )
    parser.add_argument(
        "--format",
        choices=["tsv", "csv"],
        default="tsv",
        help="Output format",
    )
    parser.add_argument(
        "--include-zero-match",
        action="store_true",
        help="Include rows where matched skills is zero",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.0,
        help="Only include rows with Skill Gap Score >= this value (default: 0.0)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_path = derive_output_path(args.jobs_file, args.output, args.format)

    users = load_user_skills(Path(args.skills_file))
    jobs = load_jobs(Path(args.jobs_file))

    if not users:
        print("No user skills found.")
        return 1

    if not jobs:
        print("No jobs found.")
        return 1

    output_rows: List[Tuple[str, Job, Set[str], Set[str], float]] = []
    for user in users:
        for job in jobs:
            matched, missing, score = score_user_for_job(user, job)

            if not args.include_zero_match and not matched:
                continue
            if score < args.min_score:
                continue

            output_rows.append((user.user_id, job, matched, missing, score))

    # Higher score first, then more matches, then stable title sort.
    output_rows.sort(key=lambda x: (-x[4], -len(x[2]), x[1].job_title.lower()))

    write_results(output_path, output_rows, args.format)
    print(f"Wrote {len(output_rows)} rows to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
