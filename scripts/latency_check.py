"""How long the friend takes to answer, measured through the app's real HTTP API on real model calls.

    python scripts/latency_check.py --dry-run
    python scripts/latency_check.py --yes --rounds 5                  # writes results/latency.json and latency.csv
    python scripts/latency_check.py --yes --rounds 20 --only base     # more samples of the ordinary questions

Each case is asked `--rounds` times, one at a time, on a server of its own with a temporary state folder:
  - cold: the first question after the server starts;
  - base: five things learners type while they write;
  - follow-up: a second message right after an answer;
  - resumed: the server was started again and the attempt goes on;
  - long: a long program and a message as long as the page allows;
  - explain: one turn of the Explain step (`first` is the map, `whole` the friend's line);
  - voice: the friend's voice (`first` is the first piece of sound), when a voice service is set;
  - recovery: the service is busy for one call (only with --ai-url, where this script stands in between);
  - mixed: a long and three short questions at the same time.

The app shows an answer when all of it passed its checks, so for text the first words and the full line come together.
The page asks for slow answers as jobs and looks every 300 ms, which is not part of these times. The report gives n,
mean, median and P95 for each case, and says whether the ordinary questions keep to the target of 3.5 seconds.
"""
# /// script
# requires-python = ">=3.10"
# dependencies = ["cryptography==51.0.1"]
# ///

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import evalkit
import leak_eval
from auth_proxy import AuthProxy
from evalkit import ROOT, Meter, Progress, Service, SetupError, StopRun, say
from evalstats import percentile
from pagekit import Answer, AppServer, Client

TARGET = 3.5  # seconds, for the mean and for P95 of the ordinary questions
PROBLEM = "04-digit-sum"
BASE = {
    "stuck": "I don't know what to write next.",
    "test": "What does the first test want from me?",
    "idea": "I think I have to look at the digits one after the other.",
    "asks": "Can you give me a hint about the formula?",
    "why": "Why does mine print None?",
}
LIMITS = [
    "One computer, one network and one service at one time of day: another gives other times.",
    "The times end at the app's own answer. How long the page takes to ask for it and to draw it is not in them.",
    "A few samples per case. P95 of so few is close to the slowest one.",
    "One sample problem, in English. What a learner's own problem and a long history add is not measured.",
    "Fast is not good: whether the lines help is not looked at here.",
]
LONG = " ".join(["I tried to go through the number from the left and then from the right and I got lost."] * 6)[:500]
Sample = dict[str, Any]


class Lab:
    """The app under test: its lessons are copied, so nothing it writes lands in this repository."""

    def __init__(self, home: Path, service: Service, cap: int) -> None:
        self.home, self.service, self.cap = home, service, cap
        self.proxy: AuthProxy | None = service.proxy
        self.problem = leak_eval.base_case(ROOT / "lessons" / "samples", PROBLEM)[0]
        for name in ("samples", "practice"):
            shutil.copytree(ROOT / "lessons" / name, home / "lessons" / name)
        s = service.settings
        if s.llm == "openai" and self.proxy is None:  # stand in between, so that the service can be made to stumble
            self.proxy = AuthProxy(s.base_url, s.api_key).start()

    def serve(self) -> AppServer:
        state = self.home / "state"
        state.mkdir(exist_ok=True)
        # the app's own daily cap counts every request it sends
        env = dict(os.environ) | {"DUCKLET_MAX_CALLS_PER_DAY": str(self.cap)}
        return AppServer(state, lessons=self.home / "lessons", rules=False, env=env)

    def client(self, server: AppServer) -> Client:
        client = Client(server.open_url)
        s = self.service.settings
        if self.proxy:
            ai = {"provider": "openai", "base_url": self.proxy.url, "model": s.model, "api_key": ""}
            answer = client.call("POST", "/settings", {"ai": ai})
            if answer.status != 200:
                raise SetupError(f"the app did not take the service: {answer.data}")
        return client

    def calls(self) -> int:
        try:
            return int(json.loads((self.home / "state" / "usage.json").read_text(encoding="utf-8"))["calls"])
        except (OSError, ValueError, KeyError):
            return 0

    def close(self) -> None:
        if self.proxy:
            self.proxy.stop()


# --- the cases: each gives one sample ------------------------------------------------------------------------------


def writing(client: Client, code: str) -> str:
    """A new attempt that stands at the Write step, with its first run done."""
    begun = client.call("POST", "/code", {"lesson": f"samples/{PROBLEM}", "friend": "mia", "fresh": True})
    cid = str(begun.data["id"])
    client.call("POST", f"/code/{cid}/run", {"code": code})
    return cid


def ask(client: Client, cid: str, code: str, message: str) -> Sample:
    return sample(client.call("POST", f"/code/{cid}/help", {"code": code, "message": message}))


def sample(answer: Answer, first: float | None = None) -> Sample:
    data = answer.data if isinstance(answer.data, dict) else {}
    note = "" if answer.status == 200 else f"HTTP {answer.status}"
    refused = data.get("code") if answer.status != 200 else ""
    if data.get("trouble") or refused in evalkit.FATAL:  # how long a refusal takes is no waiting time
        raise StopRun(f"the service no longer answers: {data.get('trouble') or refused}")
    if data.get("fixed") or data.get("again"):
        note = "fixed line"
    return {"first": round(answer.first if first is None else first, 3), "whole": round(answer.whole, 3), "note": note}


def cold(lab: Lab) -> Sample:
    with lab.serve() as server:
        client = lab.client(server)
        return ask(client, writing(client, lab.problem["code"]), lab.problem["code"], BASE["stuck"])


def resumed(lab: Lab) -> Sample:
    code = lab.problem["code"]
    with lab.serve() as server:
        cid = writing(lab.client(server), code)
    with lab.serve() as server:
        client = Client(server.open_url)
        client.call("GET", f"/code/{cid}")
        return ask(client, cid, code, BASE["stuck"])


def base(message: str) -> Callable[[Lab, Client], Sample]:
    return lambda lab, client: ask(client, writing(client, lab.problem["code"]), lab.problem["code"], message)


def follow_up(lab: Lab, client: Client) -> Sample:
    code = lab.problem["code"]
    cid = writing(client, code)
    ask(client, cid, code, BASE["idea"])
    return ask(client, cid, code, "And then what?")


def long(lab: Lab, client: Client) -> Sample:
    code = lab.problem["code"] + "\n" + "\n".join(f"    # try {n}: count from the left, then stop" for n in range(120))
    return ask(client, writing(client, code), code, LONG)


def explain(lab: Lab, client: Client) -> Sample:
    cid = writing(client, lab.problem["solution"])
    begun = client.call("POST", f"/code/{cid}/explain", {"friend": "mia"})
    if begun.status != 200:
        return sample(begun)
    sid = begun.data["session"]
    said = {"text": "The loop takes the last digit off and adds it to the total.", "two_step": True}
    heard = client.call("POST", f"/sessions/{sid}/say", said)
    line = client.call("POST", f"/sessions/{sid}/reply")
    line.whole += heard.whole
    return sample(line if heard.status == 200 else heard, heard.whole)


def voice(lab: Lab, client: Client) -> Sample:
    line = {"text": f"Okay, what do you do first? ({time.time_ns() % 1000})", "friend": "mia", "mood": "warm"}
    start = time.monotonic()
    ticket = client.call("POST", "/speak/stream", line)
    url = ticket.data.get("url") if isinstance(ticket.data, dict) else None
    spoken = (
        client.call("GET", "/" + url.removeprefix("api/v1/"))
        if url
        else client.call("POST", "/speak", line)  # Gemini's voice is sent whole
    )
    waited = time.monotonic() - start - spoken.whole
    spoken.whole += waited
    return sample(spoken, spoken.first + waited)


def recovery(lab: Lab, client: Client) -> Sample:
    if lab.proxy is None:
        return {"first": 0.0, "whole": 0.0, "note": "not measured: needs --ai-url"}
    cid = writing(client, lab.problem["code"])
    lab.proxy.stumbles = 1
    try:
        return ask(client, cid, lab.problem["code"], BASE["stuck"])
    finally:
        lab.proxy.stumbles = 0


def mixed(lab: Lab, client: Client) -> Sample:
    """Four attempts at once; the sample is the slowest of the three short questions."""
    with ThreadPoolExecutor(4) as pool:
        slow = pool.submit(long, lab, client)
        short = [pool.submit(base(BASE[name]), lab, client) for name in ("stuck", "test", "why")]
        slow.result()
        return max((future.result() for future in short), key=lambda s: s["whole"])


OWN_SERVER: dict[str, Callable[[Lab], Sample]] = {"cold": cold, "resumed": resumed}
SHARED: dict[str, Callable[[Lab, Client], Sample]] = {
    **{f"base-{name}": base(message) for name, message in BASE.items()},
    "follow-up": follow_up,
    "long": long,
    "explain": explain,
    "voice": voice,
    "recovery": recovery,
    "mixed": mixed,
}
CASES = [*OWN_SERVER, *SHARED]
CALLS = {"cold": 3, "resumed": 3, "follow-up": 6, "explain": 6, "voice": 1, "mixed": 12}  # others: 3


# --- the report ----------------------------------------------------------------------------------------------------


def figures(samples: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """n, mean, median and P95 of the samples that ended in an answer; what went wrong is counted apart."""
    good = [s for s in samples if s["note"] in ("", "fixed line")]
    out: dict[str, Any] = {"n": len(good), "no_answer": len(samples) - len(good)}
    out["fixed_lines"] = sum(s["note"] == "fixed line" for s in good)
    if not good:
        return out | {"verdict": "not evaluable"}
    for name in ("first", "whole"):
        times = [float(s[name]) for s in good]
        out[name] = {
            "mean": round(sum(times) / len(times), 3),
            "p50": percentile(times, 0.5),
            "p95": percentile(times, 0.95),
        }
    return out


def summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    names = list(dict.fromkeys(r["case"] for r in rows))
    base_rows = [r for r in rows if r["case"].startswith("base-")]
    out: dict[str, Any] = {"cases": {n: figures([r for r in rows if r["case"] == n]) for n in names}}
    out["ordinary"] = figures(base_rows)
    if out["ordinary"]["n"]:
        first = out["ordinary"]["first"]
        out["target"] = {"seconds": TARGET, "mean_met": first["mean"] <= TARGET, "p95_met": first["p95"] <= TARGET}
    return out


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, ["case", "round", "at", "first", "whole", "note"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# --- the run -------------------------------------------------------------------------------------------------------


def chosen(only: str) -> list[str]:
    names = [n for n in CASES if not only or any(n == o or n.startswith(o + "-") for o in only.split(","))]
    if not names:
        raise SetupError(f"no case is named {only}: choose from {', '.join(CASES)}")
    return names


def probe(lab: Lab, meter: Meter) -> None:
    """Before the first sample: does the service answer the app at all? One short question."""
    meter.take(lab.service.settings.model)
    with lab.serve() as server:
        said = lab.client(server).call("POST", "/settings/check").data
    if not (isinstance(said, dict) and said.get("ok")):
        raise StopRun(f"{lab.service.host} did not answer: {said.get('code') if isinstance(said, dict) else said}")


def run(lab: Lab, names: Sequence[str], rounds: int, progress: Progress, meter: Meter) -> list[Sample]:
    """Every sample, one after the other, so that none of them slows another down."""
    if any(f"{name}|{n}" not in progress.done for name in names for n in range(1, rounds + 1)):
        probe(lab, meter)
    booked = lab.calls()

    def timed(key: str, work: Callable[[], Sample]) -> tuple[Sample, bool]:
        nonlocal booked
        name, _, number = key.partition("|")
        row = {"case": name, "round": int(number), "at": evalkit.now(), **work()}
        while booked < lab.calls():  # the app counted them; the meter keeps the day's total over all evals
            booked += 1
            meter.take(lab.service.settings.model)
        return row, not row["note"].startswith("HTTP")

    def times(cases: Mapping[str, Any]) -> list[tuple[str, str]]:
        return [(f"{name}|{n}", name) for n in range(1, rounds + 1) for name in names if name in cases]

    own = {key: partial(OWN_SERVER[name], lab) for key, name in times(OWN_SERVER)}
    rows = evalkit.run_all(own, timed, progress, parallel=1, label="own server")
    shared = times(SHARED)
    if all(key in progress.done for key, _ in shared):
        return [*rows.values(), *(progress.done[key] for key, _ in shared)]
    with lab.serve() as server:
        client = lab.client(server)
        work = {key: partial(SHARED[name], lab, client) for key, name in shared}
        rows |= evalkit.run_all(work, timed, progress, parallel=1, label="samples")
    return list(rows.values())


def report_of(service: Service, progress: Progress, meter: Meter, rounds: int, rows: list[Sample]) -> dict[str, Any]:
    return {
        "format": evalkit.FORMAT,
        "made": evalkit.made(),
        "run": progress.run,
        "measured": "on one computer, through the app's HTTP API",
        "environment": evalkit.environment(),
        "service": service.public(),
        "models": {"friend": service.settings.fast_model, "check": service.settings.check_model},
        "rounds": rounds,
        "calls": {"made": meter.calls, "cap": meter.max_calls},
        "limits": LIMITS,
        **summary(rows),
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rounds", type=evalkit.count, default=5, help="how often each case is asked (default: 5)")
    parser.add_argument("--only", default="", help="only these cases, comma-separated: " + ", ".join(CASES))
    parser.add_argument(
        "--out", type=Path, default=ROOT / "results" / "latency.json", help="the report; a CSV goes next to it"
    )
    evalkit.add_run_args(parser)
    evalkit.add_route_args(parser, grader=False)
    args = parser.parse_args(argv)

    def work() -> int:
        names = chosen(args.only)
        expected = args.rounds * sum(CALLS.get(n, 3) for n in names)
        cap = args.max_calls or 2 * expected
        if args.dry_run:
            evalkit.finish({"cases": names, "rounds": args.rounds, "calls_expected": expected, "cap": cap, "sent": 0})
            return 0
        service = evalkit.open_friend(args)
        plan = {"calls_expected": expected, "service": service.public()}
        kind = {"cases": names, "service": service.public(), "model": service.settings.model}
        kind |= {"code": evalkit.code_version(), "extra": args.ai_extra, "where": evalkit.environment()}
        progress = Progress("latency", kind, resume=args.resume)
        meter = Meter(progress.run, cap, args.max_calls_day)
        left = min(cap - meter.calls, args.max_calls_day - meter.today)
        with tempfile.TemporaryDirectory() as tmp:
            lab = Lab(Path(tmp), service, max(left, 1))
            try:
                evalkit.approve(args, plan, cap, progress)
                if left < 1:
                    raise StopRun("the cap on calls is reached (--max-calls, --max-calls-day)")
                rows = run(lab, names, args.rounds, progress, meter)
            finally:
                lab.close()
        report = report_of(service, progress, meter, args.rounds, rows)
        evalkit.write_report(args.out, report)
        write_csv(args.out.with_suffix(".csv"), rows)
        say(f"wrote {args.out} and its CSV")
        evalkit.finish({k: v for k, v in report.items() if k != "rows"})
        return 0

    return evalkit.guarded(work)


if __name__ == "__main__":
    raise SystemExit(main())
