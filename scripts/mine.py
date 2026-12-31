"""Mine local, private leads. Output contains counts, durations and source line numbers."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from heapq import heappop, heappush
import json
import re
from itertools import combinations
from statistics import median
import sys
from sources import records
from zoneinfo import ZoneInfo


CUES = ("晚安", "睡了", "去睡觉", "先下班", "今天就到这", "good night",
        "goodnight", "going to bed", "done for today", "signing off")


@dataclass
class Event:
    at: datetime
    thread: str
    text: str
    line: int
    end: datetime | None


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError
    if value.endswith("Z"):  # Python 3.10 needs an explicit offset.
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError
    return dt.astimezone(timezone.utc)


def read_events(source):
    events, seen = [], set()
    counts = dict(skipped=0, duplicates=0)
    for line, raw in enumerate(source, 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw.decode("utf-8"))
            if not isinstance(row, dict) or not isinstance(row.get("role"), str):
                raise ValueError
            if row["role"] != "user":
                counts["skipped"] += 1
                continue
            flags = (row.get("automated", False), row.get("inherited", False))
            if not all(isinstance(flag, bool) for flag in flags):
                raise ValueError
            if any(flags):
                counts["skipped"] += 1
                continue
            thread, text, mid = row["thread"], row["text"], row.get("id")
            if not isinstance(thread, str) or not thread.strip() or not isinstance(text, str):
                raise ValueError
            if mid is not None and type(mid) is not int and not (isinstance(mid, str) and mid.strip()):
                raise ValueError
            at = timestamp(row["at"])
            end = timestamp(row["end"]) if row.get("end") is not None else None
            if end is not None and end < at:
                raise ValueError
            if mid is not None:
                if (thread, mid) in seen:
                    counts["duplicates"] += 1
                    continue
                seen.add((thread, mid))
            events.append(Event(at, thread, text, line, end))
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            raise BadRow(line) from None
    events.sort(key=lambda e: e.at)  # Stable source order resolves simultaneous sends.
    counts.update(messages=len(events), threads=len({e.thread for e in events}),
                  tied_sends=sum(a.at == b.at for a, b in zip(events, events[1:])))
    return events, counts


def refs(events):
    sample = events if len(events) <= 12 else events[:6] + events[-6:]
    return [e.line for e in sample]


def elapsed(first, last):
    return (last.at - first.at).total_seconds()


def rolling(events, minutes):
    """Each run of consecutive messages to one thread counts as a single visit."""
    window = timedelta(minutes=minutes)
    visits = Counter()
    left = switches = 0
    best = dict(busiest_threads=None, most_switches=None, hub_returns=None)
    for right, event in enumerate(events):
        if not right or event.thread != events[right - 1].thread:
            switches += int(right > 0)
            visits[event.thread] += 1
        while event.at - events[left].at > window:
            old = events[left].thread
            left += 1
            if old != events[left].thread:
                switches -= 1
                visits[old] -= 1
                if not visits[old]:
                    del visits[old]
        # Only the incoming thread can set a new return record.
        for key, value in (("busiest_threads", len(visits)), ("most_switches", switches),
                           ("hub_returns", visits[event.thread] - 1)):
            if value and (best[key] is None or value > best[key][0]):
                best[key] = (value, left, right)

    for key, record in best.items():
        if not record:
            continue
        count, start, stop = record
        group = events[start:stop + 1]
        result = dict(count=count, messages=len(group), lines=refs(group),
                      span_seconds=elapsed(group[0], group[-1]))
        if key == "hub_returns":
            hub = group[-1].thread
            entries = [e for i, e in enumerate(group)
                       if e.thread == hub and (not i or group[i-1].thread != hub)]
            result["hub_lines"] = refs(entries)
        best[key] = result
    return best


def thread_patterns(events, tz):
    previous, daily, short = {}, defaultdict(dict), defaultdict(list)
    hiatus = None
    for event in events:
        thread = event.thread
        if thread in previous:
            gap = elapsed(previous[thread], event)
            if gap and (not hiatus or gap > hiatus["seconds"]):
                hiatus = dict(seconds=gap, lines=[previous[thread].line, event.line])
        previous[thread] = event
        daily[thread].setdefault(event.at.astimezone(tz).date(), event)
        phrase = " ".join(event.text.casefold().split())
        if 1 <= len(phrase) <= 12:
            short[phrase].append(event)

    repeated = []
    for group in short.values():
        first = {}
        for event in group:
            first.setdefault(event.thread, event)
        if len(first) > 1:
            repeated.append(dict(threads=len(first), messages=len(group), lines=refs(list(first.values()))))
    repeated.sort(key=lambda r: (r["threads"], r["messages"]), reverse=True)
    returns = [days for days in daily.values() if len(days) > 1]
    longest = max(returns, key=len, default={})
    return dict(longest_hiatus=hiatus, repeated_short=repeated[:5],
                multiday=dict(threads=len(returns), most_days=len(longest),
                              lines=refs(list(longest.values()))))


def language_shifts(events, minutes, cues):
    """Surface length changes and opening phrases for a separate reading pass."""
    runs, best = {}, []
    starts, standalone = [], 0
    for event in events:
        text = event.text.strip()
        size = len(text)
        run = runs.get(event.thread, [])
        if run and (size <= run[-1][0] or not 0 < elapsed(run[-1][1], event) <= minutes * 60):
            run = []
        if size:
            run.append((size, event))
            if len(run) >= 3 and len(run) > len(best):
                best = run
        runs[event.thread] = run
        lowered = text.casefold()
        if lowered.startswith(cues):
            starts.append(event)
            standalone += int(lowered in cues)
    sample = best if len(best) <= 12 else best[:6] + best[-6:]
    return dict(
        growing_run=dict(messages=len(best), lengths=[n for n, _ in sample],
                         lines=[e.line for _, e in sample]) if best else None,
        opening_cue=dict(starts=len(starts), standalone=standalone, lines=refs(starts)),
    )


def echoes(events):
    """Pairs with uncommon shared text. Never expose the matching fragment itself."""
    locations = {}
    for index, event in enumerate(events):
        text = event.text.strip().casefold()
        if len(text) > 300 or "://" in text:
            continue
        bits = set(re.findall(r"[a-z]{5,}", text))
        for chunk in re.findall(r"[一-鿿]{2,}", text):
            bits.update(chunk[i:i+2] for i in range(len(chunk) - 1))
        for bit in bits:
            hits = locations.setdefault(bit, [])
            if len(hits) <= 4:
                hits.append(index)
    evidence = Counter()
    for hits in locations.values():
        if 2 <= len(hits) <= 4:
            for i, j in combinations(hits, 2):
                left, right = events[i], events[j]
                if left.thread != right.thread and left.text.strip().casefold() != right.text.strip().casefold():
                    evidence[i, j] += 1
    pairs = sorted(evidence, key=lambda ij: (-evidence[ij], ij))[:10]
    return [dict(lines=[events[i].line, events[j].line], shared=evidence[i, j],
                 span_seconds=elapsed(events[i], events[j])) for i, j in pairs]


def signoff(events, cues):
    gaps, baseline = [], []
    quickest = None
    censored = 0
    for i, event in enumerate(events):
        text = event.text.casefold()
        match = any(cue in text for cue in cues)
        if i + 1 == len(events):
            censored = int(match)
            break
        following = events[i + 1]
        gap = elapsed(event, following)
        if match:
            gaps.append(gap)
            if not quickest or gap < quickest["seconds"]:
                quickest = dict(seconds=gap, lines=[event.line, following.line],
                                same_thread=event.thread == following.thread)
        else:
            baseline.append(gap)
    return dict(total=len(gaps) + censored, censored=censored, fastest=quickest,
                median_seconds=median(gaps) if gaps else None, baseline_count=len(baseline),
                baseline_median_seconds=median(baseline) if baseline else None)


def waiting(events):
    """Count distinct threads with an observed reply interval [at, end)."""
    pending, active = [], Counter()
    covered = peak = 0
    peak_at = None
    for event in events:
        if event.end is None:
            continue
        covered += 1
        if event.end == event.at:
            continue
        while pending and pending[0][0] <= event.at:
            _, thread = heappop(pending)
            active[thread] -= 1
            if not active[thread]:
                del active[thread]
        heappush(pending, (event.end, event.thread))
        active[event.thread] += 1
        if len(active) > peak:
            peak, peak_at = len(active), event.at
    witnesses = {}
    if peak_at is not None:
        for event in events:
            if event.end and event.at <= peak_at < event.end:
                witnesses.setdefault(event.thread, event)
    return dict(with_end=covered, total=len(events), peak_threads=peak if covered else None,
                lines=refs(list(witnesses.values())))


class BadRow(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError


def main():
    parser = Parser(prog="mine.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("input", nargs="+", help="local file(s), in traversal order")
    parser.add_argument("--format", choices=("jsonl", "chatgpt", "codex"), default="jsonl")
    parser.add_argument("--year", type=int, help="year of user message in the selected timezone")
    parser.add_argument("--tz", default="UTC", help="IANA timezone for calendar days")
    parser.add_argument("--minutes", type=int, default=10, help="rolling window in minutes")
    parser.add_argument("--cue", help="replace default signoff cues with a literal substring")
    try:
        args = parser.parse_args()
        if args.minutes <= 0 or (args.cue is not None and not args.cue.strip()):
            raise ValueError
        tz = timezone.utc if args.tz == "UTC" else ZoneInfo(args.tz)
        cues = (args.cue.casefold(),) if args.cue else CUES
        if args.year is not None and not 1 <= args.year <= 9999:
            raise ValueError
        try:
            events, counts = read_events(records(args.format, args.input))
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            return report(dict(error="unexpected_source_format"))
        if args.year is not None:
            events = [e for e in events if e.at.astimezone(tz).year == args.year]
            counts.update(outside_year=counts["messages"] - len(events), messages=len(events),
                          threads=len({e.thread for e in events}),
                          tied_sends=sum(a.at == b.at for a, b in zip(events, events[1:])))
        result = dict(counts=counts, window_minutes=args.minutes, **rolling(events, args.minutes),
                      **language_shifts(events, args.minutes, cues), echoes=echoes(events),
                      **thread_patterns(events, tz), signoff=signoff(events, cues), waiting=waiting(events))
    except BadRow as exc:
        result = dict(error="invalid_row", line=exc.args[0])
    except OSError:
        result = dict(error="cannot_read_input_or_timezone")
    except (ValueError, KeyError, OverflowError):
        result = dict(error="invalid_options_or_time_range")
    except Exception:
        # Tracebacks and parser diagnostics may contain private values.
        result = dict(error="processing_failed")
    return report(result)


def report(result):
    print(json.dumps(result, indent=2))
    return 2 if "error" in result else 0


if __name__ == "__main__":
    sys.exit(main())
