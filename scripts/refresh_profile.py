"""Refresh the contest table and figures from public profile data."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import re
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
CF = "Het_shah45"
LC = "Hecoin4545"
LINKS = {
    "LeetCode": "https://leetcode.com/u/Hecoin4545/",
    "Codeforces": "https://codeforces.com/profile/Het_shah45",
    "CodeChef": "https://www.codechef.com/users/hets8949",
    "AtCoder": "https://atcoder.jp/users/Het_shah45",
}
BG, INK, MUTED, ACCENT = "#132626", "#fbf8ec", "#b8ccc3", "#a9e6c6"
LEVELS = ["#304342", "#406b60", "#548f79", "#79b99a", "#b5eed0"]


def request(url, **kwargs):
    for attempt in range(3):
        try:
            method = "POST" if "json" in kwargs else "GET"
            response = requests.request(method, url, timeout=35, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def day(seconds):
    return datetime.fromtimestamp(int(seconds), timezone.utc).date()


def github_days():
    html = request("https://github.com/users/Hecoin4545/contributions").content
    soup = BeautifulSoup(html, "html.parser")
    tips = {t["for"]: t.get_text(strip=True) for t in soup.select("tool-tip[for]")}
    calendar = {}
    for cell in soup.select("td[data-date]"):
        match = re.match(r"(No|[\d,]+) contributions? on ", tips[cell["id"]])
        if not match:
            raise ValueError("Unrecognized GitHub contribution count")
        value = match[1].replace(",", "")
        calendar[date.fromisoformat(cell["data-date"])] = 0 if value == "No" else int(value)
    if len(calendar) < 360:
        raise ValueError("Incomplete GitHub calendar")
    return calendar


def leetcode(end):
    query = """query($user:String!, $first:Int!, $last:Int!) {
      matchedUser(username:$user) {
        submitStatsGlobal { acSubmissionNum { difficulty count } }
        first:userCalendar(year:$first) { submissionCalendar }
        last:userCalendar(year:$last) { submissionCalendar }
      }
      userContestRanking(username:$user) { rating attendedContestsCount topPercentage }
      userContestRankingHistory(username:$user) { attended rating contest {startTime} }
    }"""
    first = end - timedelta(days=364)
    variables = {"user": LC, "first": first.year, "last": end.year}
    data = request("https://leetcode.com/graphql/", json={"query": query, "variables": variables}).json()["data"]
    user = data["matchedUser"]
    calendar = {}
    for key in ("first", "last"):
        calendar.update({day(t): n for t,n in json.loads(user[key]["submissionCalendar"]).items()})
    history = [(day(r["contest"]["startTime"]), r["rating"]) for r in data["userContestRankingHistory"] if r["attended"]]
    rating = data["userContestRanking"]
    solved = next(r["count"] for r in user["submitStatsGlobal"]["acSubmissionNum"] if r["difficulty"] == "All")
    return calendar, history, round(rating["rating"]), f"{solved} solved · top {rating['topPercentage']}%"


def codeforces():
    def api(method, **params):
        return request(f"https://codeforces.com/api/user.{method}", params=params).json()["result"]
    info = api("info", handles=CF)[0]
    time.sleep(2)
    entries = api("rating", handle=CF)
    time.sleep(2)
    submissions = api("status", handle=CF)
    solved = {(s["problem"].get("contestId"), s["problem"]["index"]) for s in submissions if s.get("verdict") == "OK"}
    history = [(day(r["ratingUpdateTimeSeconds"]), r["newRating"]) for r in entries]
    calendar = Counter(day(s["creationTimeSeconds"]) for s in submissions)
    return calendar, history, info["rating"], f"{len(solved)} solved · {info['rank'].title()}"


def codechef():
    data = request("https://api.codolio.com/profile", params={"userKey":"Hetshah45"}).json()["data"]
    profile = next(p for p in data["platformProfiles"]["platformProfiles"] if p["platform"] == "codechef")
    stats = profile["userStats"]
    assert stats["handle"] == "hets8949"
    contests = profile["contestActivityStats"]["contestActivityList"]
    history = [(day(c["contestDate"]), c["rating"]) for c in contests]
    calendar = {day(t): n for t,n in profile["dailyActivityStatsResponse"]["submissionCalendar"].items()}
    solved = profile["totalQuestionStats"]["totalQuestionCounts"]
    return calendar, history, stats["currentRating"], f"{solved} solved · {stats['stars']}★ · DSA rating {stats['dsaRating']}"


def atcoder(start):
    entries = request("https://atcoder.jp/users/Het_shah45/history/json").json()
    history = [(datetime.fromisoformat(r["EndTime"]).date(), r["NewRating"]) for r in entries if r["IsRated"]]
    cursor = int(datetime.combine(start, datetime.min.time(), timezone.utc).timestamp())
    submissions = {}
    while True:
        rows = request("https://kenkoooo.com/atcoder/atcoder-api/v3/user/submissions",
                       params={"user":CF, "from_second":cursor}).json()
        submissions.update({r["id"]: r for r in rows})
        if len(rows) < 500:
            break
        cursor = max(r["epoch_second"] for r in rows) + 1
        time.sleep(2)
    calendar = Counter(day(r["epoch_second"]) for r in submissions.values())
    solved = {r["problem_id"] for r in submissions.values() if r["result"] == "AC"}
    return calendar, history, history[-1][1], f"{len(solved)} solved in the calendar window"


def save(fig, name):
    fig.savefig(ASSETS / name, dpi=160, facecolor=BG, bbox_inches="tight", pad_inches=.18)
    plt.close(fig)


def heatmaps(calendars, start, end):
    monday = start - timedelta(days=start.weekday())
    fig, axes = plt.subplots(len(calendars), figsize=(10, 1.42 * len(calendars)), facecolor=BG)
    for ax, (name, counts) in zip(axes, calendars.items()):
        ax.set_facecolor(BG)
        ax.set_xlim(-.1, (end-monday).days//7 + 1)
        ax.set_ylim(7.05, -2.0)
        ax.axis("off")
        active = sum(1 for d,n in counts.items() if start <= d <= end and n > 0)
        ax.set_title(name, loc="left", fontsize=13, color=INK, weight="bold", pad=1)
        ax.set_title(f"{active} active days", loc="right", fontsize=10, color=MUTED, pad=1)
        for offset in range((end-start).days+1):
            d = start + timedelta(days=offset)
            week = (d-monday).days//7
            count = counts.get(d,0)
            level = sum(count >= threshold for threshold in (1, 3, 6, 10))
            ax.add_patch(Rectangle((week, d.weekday()), .85, .86, color=LEVELS[level], linewidth=0))
            if d.day == 1 and (end-d).days >= 12:
                ax.text(week,-.5,d.strftime("%b"),color=MUTED,fontsize=8)
    fig.subplots_adjust(hspace=.48,top=.96,bottom=.02,left=.02,right=.98)
    save(fig,"activity.png")


def rating_charts(profiles):
    fig,axes = plt.subplots(2,2,figsize=(10,4.6),facecolor=BG)
    for ax,(name,(_,history,rating,_)) in zip(axes.flat,profiles.items()):
        dates,values=zip(*sorted(history))
        ax.set_facecolor(BG)
        ax.plot(dates,values,color=ACCENT,linewidth=2,marker=".",markersize=4)
        ax.scatter(dates[-1],values[-1],color="#efbd78",s=24,zorder=3)
        ax.set_title(name,loc="left",color=INK,weight="bold",fontsize=13)
        ax.set_title(f"{rating:,}",loc="right",color=ACCENT,fontsize=13)
        ax.set_xticks([dates[0],dates[-1]], [d.strftime("%b %Y") for d in (dates[0],dates[-1])])
        ax.tick_params(colors=MUTED,labelsize=8,length=0,pad=4)
        ax.grid(axis="y",color="#344d49",linewidth=.6)
        for spine in ax.spines.values():spine.set_visible(False)
    fig.subplots_adjust(hspace=.66,wspace=.25)
    save(fig,"ratings.png")


def main():
    github = github_days()
    end = max(github)
    start = end - timedelta(days=364)
    profiles = {"LeetCode":leetcode(end), "Codeforces":codeforces(), "CodeChef":codechef(), "AtCoder":atcoder(start)}
    calendars = {name: row[0] for name,row in profiles.items()}
    combined = sum((Counter(c) for c in calendars.values()), Counter())
    heatmaps({"All four judges":combined, **calendars, "GitHub contributions":github},start,end)
    rating_charts(profiles)
    rows = ["| Platform | Current | Peak | Rated contests | Profile highlights |",
            "| --- | ---: | ---: | ---: | --- |"]
    for name,(_,history,current,detail) in profiles.items():
        peak = round(max(value for _,value in history))
        rows.append(f"| [{name}]({LINKS[name]}) | **{current:,}** | {peak:,} | {len(history)} | {detail} |")
    rows.extend(["", f"Snapshot retrieved {end:%d %b %Y}. CodeChef figures come from the latest public Codolio sync."])
    readme = ROOT / "README.md"
    content = readme.read_text(encoding="utf-8")
    before,rest = content.split("<!-- stats:start -->")
    _,after = rest.split("<!-- stats:end -->")
    section = "<!-- stats:start -->\n\n" + "\n".join(rows) + "\n\n<!-- stats:end -->"
    readme.write_text(before + section + after, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
