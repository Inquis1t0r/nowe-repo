#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fake_activity.py - dodaje losowe commity z datami z ostatnich N dni.

Skrypt nie "przepisuje" historii po fakcie - od razu tworzy commity z ustawionymi
datami (GIT_AUTHOR_DATE / GIT_COMMITTER_DATE), więc nie trzeba robić rebase'a
ani force-pusha.

Przykłady:
    python fake_activity.py                       # repo w bieżącym katalogu, 7 dni
    python fake_activity.py ~/moje-repo --days 7 --min 2 --max 6
    python fake_activity.py ~/moje-repo --dry-run # tylko pokaż plan
    python fake_activity.py ~/moje-repo --push    # utwórz commity i wypchnij
"""

import argparse
import os
import random
import secrets
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

COMMIT_MESSAGES = [
    "Update notes",
    "Fix typo",
    "Refactor helper",
    "Small improvement",
    "Tweak config",
    "Clean up code",
    "Update docs",
    "Minor changes",
    "Improve readability",
    "Add TODO",
    "Adjust formatting",
    "Small fix",
    "Update log",
    "WIP",
]


def git(args, repo, env=None, check=True):
    """Uruchamia polecenie git w katalogu repo i zwraca stdout."""
    result = subprocess.run(
        ["git", *args], cwd=repo, env=env, capture_output=True, text=True
    )
    if check and result.returncode != 0:
        sys.exit(f"Błąd: git {' '.join(args)}\n{result.stderr.strip()}")
    return result.stdout.strip()


def is_git_repo(repo: Path) -> bool:
    result = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=repo, capture_output=True, text=True,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def build_plan(days, min_commits, max_commits, skip_chance, start_hour, end_hour, now):
    """Zwraca posortowaną listę dat (naive, czas lokalny) dla przyszłych commitów."""
    plan = []
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    for offset in range(days - 1, -1, -1):  # od najstarszego dnia do dzisiaj
        if random.random() < skip_chance:
            continue

        day = today - timedelta(days=offset)
        window_start = day.replace(hour=start_hour)
        window_end = day.replace(hour=end_hour, minute=59, second=59)

        # dzisiaj nie możemy tworzyć commitów z przyszłości
        if window_end > now:
            window_end = now - timedelta(minutes=1)
        if window_end <= window_start:
            continue

        span = int((window_end - window_start).total_seconds())
        count = random.randint(min_commits, max_commits)
        stamps = sorted(
            window_start + timedelta(seconds=random.randint(0, span))
            for _ in range(count)
        )
        plan.extend(stamps)

    return plan


def make_commit(repo: Path, filename: str, when: datetime, message: str):
    """Dopisuje linię do pliku i tworzy commit z podaną datą."""
    path = repo / filename
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{when:%Y-%m-%d %H:%M:%S} {secrets.token_hex(4)}\n")

    git(["add", filename], repo)

    date = when.strftime("%Y-%m-%d %H:%M:%S")
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    git(["commit", "--quiet", "--no-gpg-sign", "-m", message], repo, env=env)


def main():
    p = argparse.ArgumentParser(
        description="Dodaje losowe commity z datami z ostatnich N dni."
    )
    p.add_argument("repo", nargs="?", default=".", help="ścieżka do repozytorium (domyślnie: .)")
    p.add_argument("--days", type=int, default=7, help="ile dni wstecz (domyślnie: 7, wliczając dzisiaj)")
    p.add_argument("--min", dest="min_commits", type=int, default=1, help="min. commitów dziennie (domyślnie: 1)")
    p.add_argument("--max", dest="max_commits", type=int, default=5, help="max. commitów dziennie (domyślnie: 5)")
    p.add_argument("--skip-chance", type=float, default=0.0,
                   help="szansa 0-1 na pominięcie dnia, dla większego realizmu (domyślnie: 0)")
    p.add_argument("--file", default="activity.log", help="plik modyfikowany w commitach (domyślnie: activity.log)")
    p.add_argument("--start-hour", type=int, default=9, help="najwcześniejsza godzina commitu (domyślnie: 9)")
    p.add_argument("--end-hour", type=int, default=22, help="najpóźniejsza godzina commitu (domyślnie: 22)")
    p.add_argument("--seed", type=int, help="ziarno losowania (powtarzalny wynik)")
    p.add_argument("--init", action="store_true", help="wykonaj 'git init', jeśli katalog nie jest repozytorium")
    p.add_argument("--push", action="store_true", help="po utworzeniu commitów wykonaj git push")
    p.add_argument("--remote", default="origin", help="nazwa remote'a do pusha (domyślnie: origin)")
    p.add_argument("--dry-run", action="store_true", help="tylko pokaż plan, nic nie zapisuj")
    args = p.parse_args()

    # --- walidacja argumentów ---
    if args.days < 1:
        p.error("--days musi być >= 1")
    if not 0 <= args.min_commits <= args.max_commits:
        p.error("wymagane: 0 <= --min <= --max")
    if not 0 <= args.skip_chance <= 1:
        p.error("--skip-chance musi być w zakresie 0-1")
    if not (0 <= args.start_hour <= args.end_hour <= 23):
        p.error("wymagane: 0 <= --start-hour <= --end-hour <= 23")

    if args.seed is not None:
        random.seed(args.seed)

    repo = Path(args.repo).expanduser().resolve()
    if not repo.is_dir():
        sys.exit(f"Katalog nie istnieje: {repo}")

    # --- repozytorium ---
    if not is_git_repo(repo):
        if args.init and not args.dry_run:
            git(["init", "-b", "main"], repo)
            print(f"Zainicjalizowano repozytorium w {repo}")
        elif not args.init:
            sys.exit(f"{repo} nie jest repozytorium git (użyj --init lub najpierw sklonuj repo).")

    # --- tożsamość autora ---
    if not args.dry_run:
        email = git(["config", "user.email"], repo, check=False)
        name = git(["config", "user.name"], repo, check=False)
        if not email or not name:
            sys.exit(
                "Brak user.name / user.email. Ustaw je, np.:\n"
                '  git config --global user.name "Twoje Imię"\n'
                '  git config --global user.email "twoj@mail.com"\n'
                "E-mail musi być przypisany do Twojego konta GitHub, "
                "inaczej commity nie pojawią się na wykresie aktywności."
            )

    # --- plan ---
    now = datetime.now().replace(microsecond=0)
    plan = build_plan(
        args.days, args.min_commits, args.max_commits,
        args.skip_chance, args.start_hour, args.end_hour, now,
    )
    if not plan:
        sys.exit("Plan jest pusty - nie ma czego commitować (zmień parametry).")

    print(f"Zaplanowano {len(plan)} commitów w {repo}:")
    for when in plan:
        print(f"  {when:%Y-%m-%d %H:%M:%S}")

    if args.dry_run:
        print("\nTryb --dry-run: nic nie zapisano.")
        return

    # --- tworzenie commitów ---
    for when in plan:
        make_commit(repo, args.file, when, random.choice(COMMIT_MESSAGES))
    print(f"\nUtworzono {len(plan)} commitów.")

    # --- push ---
    if args.push:
        branch = git(["branch", "--show-current"], repo)
        print(f"Wypycham gałąź '{branch}' do '{args.remote}'...")
        git(["push", "-u", args.remote, branch], repo)
        print("Gotowe.")
    else:
        print("Aby wysłać zmiany na GitHub: git push")


if __name__ == "__main__":
    main()