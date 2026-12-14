"""Render the three README cards from the GitHub contribution calendar."""
import argparse
import json
import subprocess
from datetime import date, timedelta
from html import escape
from pathlib import Path

QUERY = """
query($login: String!, $after: String, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    followers { totalCount }
    repositories(first: 100, after: $after, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes { stargazerCount }
      pageInfo { hasNextPage endCursor }
    }
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

PALETTE = ("#fdad74", "#c29bfa", "#7cdec1", "#f1ca87", "#f3a9cc")
HEAT = ("#3a2b25", "#7d4833", "#a85b3d", "#cc7853", "#f4a879")


def profile_data(login, start, end):
    after = None
    stars = 0
    while True:
        result = subprocess.run(
            ["gh", "api", "graphql", "--input", "-"],
            input=json.dumps({"query": QUERY, "variables": {
                "login": login, "after": after,
                "from": start.isoformat() + "T00:00:00Z",
                "to": end.isoformat() + "T23:59:59Z",
            }}),
            text=True,
            capture_output=True,
            check=True,
        )
        response = json.loads(result.stdout)
        user = response.get("data", {}).get("user")
        if response.get("errors") or not user:
            raise RuntimeError("GitHub did not return complete profile data")
        repos = user["repositories"]
        stars += sum(repo["stargazerCount"] for repo in repos["nodes"])
        if not repos["pageInfo"]["hasNextPage"]:
            return user, stars
        after = repos["pageInfo"]["endCursor"]


def streaks(counts):
    run = longest = 0
    for count in counts:
        run = run + 1 if count else 0
        longest = max(longest, run)
    # An empty current day does not break a streak before the day ends.
    if counts and not counts[-1]:
        run = 0
        for count in reversed(counts[:-1]):
            if not count:
                break
            run += 1
    return run, longest


def label(x, y, value, color, size, centered=False):
    anchor = ' text-anchor="middle"' if centered else ""
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}"{anchor}>{escape(str(value))}</text>'


def card(width, height, description, content, background="#21182d", border="#513c65"):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"'
        f' role="img" aria-label="{escape(description, quote=True)}">'
        f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14"'
        f' fill="{background}" stroke="{border}"/>'
        f'<g font-family="system-ui,sans-serif">{"".join(content)}</g></svg>\n'
    )


def numbers(width, title, metrics):
    content = [label(20, 32, title, "#ffbc87", 17)]
    for index, (name, value) in enumerate(metrics):
        x = round(width * (index + 0.5) / len(metrics), 1)
        content.extend([
            label(x, 94, f"{value:,}", PALETTE[index], 31, True),
            label(x, 119, name, "#eee1fc", 13, True),
        ])
    details = ", ".join(f"{value:,} {name.lower()}" for name, value in metrics)
    return card(width, 158, f"{title}. {details}", content)


def activity(start, end, counts):
    total = sum(counts)
    title = f"GitHub activity · last 365 days · {total:,} contributions"
    content = [label(36, 36, title, "#e6a783", 17)]
    offset = (start.weekday() + 1) % 7
    for index, count in enumerate(counts):
        week, weekday = divmod(index + offset, 7)
        current = start + timedelta(days=index)
        x, y = 36 + week * 15, 61 + weekday * 14
        color = HEAT[min(count, len(HEAT) - 1)]
        content.append(
            f'<rect x="{x}" y="{y}" width="11" height="10" rx="2" fill="{color}">'
            f'<title>{current.isoformat()} · {count} contributions</title></rect>'
        )
    content.append(label(36, 181, f"{start:%d %b %Y} to {end:%d %b %Y} (UTC)", "#e3c9b8", 13))
    return card(900, 202, title, content, "#261e1b", "#624337")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", required=True)
    parser.add_argument("--output", type=Path, default=Path("assets"))
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    end = args.through
    start = end - timedelta(days=364)
    user, stars = profile_data(args.login, start, end)
    contributions = user["contributionsCollection"]
    by_date = {
        day["date"]: day["contributionCount"]
        for week in contributions["contributionCalendar"]["weeks"]
        for day in week["contributionDays"]
    }
    if not by_date:
        raise RuntimeError("GitHub returned an empty contribution calendar")
    counts = [
        by_date.get((start + timedelta(days=index)).isoformat(), 0)
        for index in range(365)
    ]
    current, longest = streaks(counts)
    files = {
        "activity.svg": activity(start, end, counts),
        "streak.svg": numbers(440, "Contribution streak · last 365 days", [
            ("Contributions", sum(counts)), ("Current days", current), ("Longest days", longest),
        ]),
        "milestones.svg": numbers(900, "GitHub milestones · commits and PRs over the last 365 days", [
            ("Commits", contributions["totalCommitContributions"]),
            ("Stars", stars),
            ("Original public repos", user["repositories"]["totalCount"]),
            ("Pull requests", contributions["totalPullRequestContributions"]),
            ("Followers", user["followers"]["totalCount"]),
        ]),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    for filename, artwork in files.items():
        (args.output / filename).write_text(artwork, encoding="utf-8")


if __name__ == "__main__":
    main()
