"""Move every date in the mock data so the demo is centered on today.

The README records the date the data is currently centered on. This script
moves every date by the number of days between that date and today (or the
date given as an argument, YYYY-MM-DD), then writes the new center date back
to the README. Run by .github/workflows/refresh-dates.yml; also runnable by
hand from the repository root:

    python3 .github/refresh-dates.py [YYYY-MM-DD]
"""

import datetime as dt
import email.utils
import json
import re
import sys
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
MONTH = "(" + "|".join(MONTHS) + ")"
README_ANCHOR = re.compile(r"centered on \*\*" + MONTH + r" (\d{1,2}), (\d{4})\*\*")


def spell(d):
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def nth_weekday(year, month, weekday, n):
    """The nth given weekday of a month (Monday is 0); n=-1 for the last."""
    if n > 0:
        first = dt.date(year, month, 1)
        return first + dt.timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - weekday) % 7)


def holidays(year):
    """Federal holidays, plus the day after Thanksgiving and Christmas Eve."""
    fixed = [dt.date(year, 1, 1), dt.date(year, 6, 19), dt.date(year, 7, 4),
             dt.date(year, 11, 11), dt.date(year, 12, 24), dt.date(year, 12, 25)]
    observed = set(fixed)
    for d in fixed:
        if d.weekday() == 5:
            observed.add(d - dt.timedelta(days=1))
        if d.weekday() == 6:
            observed.add(d + dt.timedelta(days=1))
    thanksgiving = nth_weekday(year, 11, 3, 4)
    return observed | {
        nth_weekday(year, 1, 0, 3),   # Martin Luther King Jr. Day
        nth_weekday(year, 2, 0, 3),   # Presidents' Day
        nth_weekday(year, 5, 0, -1),  # Memorial Day
        nth_weekday(year, 9, 0, 1),   # Labor Day
        nth_weekday(year, 10, 0, 2),  # Columbus Day
        thanksgiving,
        thanksgiving + dt.timedelta(days=1),
    }


def is_business_day(d):
    # Next year's list too: a New Year's Day on a Saturday is observed on
    # the 31st of December.
    return d.weekday() < 5 and d not in holidays(d.year) | holidays(d.year + 1)


def shift_datetime(iso, days):
    """Move a local Central time by whole days, keeping the clock time, onto a
    business day, with the offset that is correct for the new date."""
    old = dt.datetime.fromisoformat(iso)
    d = old.date() + dt.timedelta(days=days)
    # Saturday and holidays fall back to the day before; Sunday goes forward.
    step = dt.timedelta(days=1 if d.weekday() == 6 else -1)
    while not is_business_day(d):
        d += step
    return dt.datetime.combine(d, old.time(), CENTRAL)


def shift_month(month_name, year, months):
    n = int(year) * 12 + MONTHS.index(month_name) + months
    return MONTHS[n % 12], n // 12


def shift_prose(text, months):
    """Move "April 2027" and "April through November 2027" by whole months."""
    def rep(m):
        if not m.group(1):
            return "%s %d" % shift_month(m.group(2), m.group(3), months)
        m1, y1 = shift_month(m.group(1), m.group(3), months)
        m2, y2 = shift_month(m.group(2), m.group(3), months)
        return f"{m1} through {m2} {y2}" if y1 == y2 else f"{m1} {y1} through {m2} {y2}"
    return re.sub(r"(?:" + MONTH + r" through )?" + MONTH + r" (\d{4})\b", rep, text)


def bids_due(when):
    hour = when.hour % 12 or 12
    ampm = "AM" if when.hour < 12 else "PM"
    return f"{spell(when)}, {hour}:{when.minute:02d} {ampm} Central time"


def main():
    readme = open("README.md").read()
    m = README_ANCHOR.search(readme)
    old_center = dt.date(int(m.group(3)), MONTHS.index(m.group(1)) + 1, int(m.group(2)))
    if len(sys.argv) > 1:
        new_center = dt.date.fromisoformat(sys.argv[1])
    else:
        new_center = dt.datetime.now(CENTRAL).date()
    days = (new_center - old_center).days
    months = (new_center.year - old_center.year) * 12 + new_center.month - old_center.month
    if days == 0:
        print(f"Already centered on {spell(new_center)}.")
        return
    print(f"Moving dates {days} days, from {spell(old_center)} to {spell(new_center)}.")

    data = json.load(open("data/solicitations.json"))
    for s in data["solicitations"]:
        num = s["solicitationNumber"]
        old_deadline = dt.datetime.fromisoformat(s["deadline"]).date()
        deadline = shift_datetime(s["deadline"], days)
        s["deadline"] = deadline.isoformat()
        if s["questionsDeadline"]:
            s["questionsDeadline"] = shift_datetime(s["questionsDeadline"], days).isoformat()
        if s["preBidMeeting"]:
            s["preBidMeeting"]["datetime"] = shift_datetime(s["preBidMeeting"]["datetime"], days).isoformat()
        s["postedDate"] = (dt.date.fromisoformat(s["postedDate"]) + dt.timedelta(days=days)).isoformat()

        # A full date written in the text is the bid deadline; nothing else
        # is allowed one, so anything else stops the run.
        def full_date(m):
            written = dt.date(int(m.group(3)), MONTHS.index(m.group(1)) + 1, int(m.group(2)))
            if written != old_deadline:
                sys.exit(f"{num}: text names {m.group(0)}, which is not its deadline.")
            return spell(deadline)
        for key, value in s.items():
            if isinstance(value, str):
                value = re.sub(MONTH + r" (\d{1,2}), (\d{4})", full_date, value)
                s[key] = shift_prose(value, months)

        posted = dt.date.fromisoformat(s["postedDate"])
        others = [dt.datetime.fromisoformat(x) for x in
                  (s["questionsDeadline"], (s["preBidMeeting"] or {}).get("datetime")) if x]
        if posted > new_center or any(x.date() <= posted or x >= deadline for x in others):
            sys.exit(f"{num}: dates are out of order after moving them.")

    with open("data/solicitations.json", "w") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    # The feed's items are copies of records in the JSON; take their dates
    # from there. Items are published at 9:00 AM Central on the posted date.
    by_number = {s["solicitationNumber"]: s for s in data["solicitations"]}
    published = []

    def item_rep(m):
        s = by_number[re.search(r"<guid[^>]*>([^<]+)</guid>", m.group(0)).group(1)]
        pub = dt.datetime.combine(dt.date.fromisoformat(s["postedDate"]), dt.time(9), CENTRAL)
        published.append(pub)
        item = re.sub(r"<pubDate>[^<]+</pubDate>",
                      f"<pubDate>{email.utils.format_datetime(pub)}</pubDate>", m.group(0))
        return re.sub(r"Bids due: [^<]+",
                      "Bids due: " + bids_due(dt.datetime.fromisoformat(s["deadline"])), item)

    rss = re.sub(r"<item>.*?</item>", item_rep, open("rss.xml").read(), flags=re.S)
    rss = re.sub(r"<lastBuildDate>[^<]+</lastBuildDate>",
                 f"<lastBuildDate>{email.utils.format_datetime(max(published))}</lastBuildDate>", rss)
    open("rss.xml", "w").write(rss)

    open("README.md", "w").write(
        README_ANCHOR.sub(f"centered on **{spell(new_center)}**", readme))


main()
