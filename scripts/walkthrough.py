"""Run UI checks, optionally recording the real browser session and test output."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
SIZE = {"width": 1440, "height": 960}
USER = "walkthrough"
STYLE = """<style>
body{background:#10223d;color:#f4f8ff;margin:60px;font:22px system-ui}
h1{font-size:42px;margin:22px 0}small{color:#f0c56a;letter-spacing:2px}
pre{padding:26px;line-height:1.6;border:1px solid #4a6485;border-radius:12px;
white-space:pre-wrap;background:#091831;color:#dceaff;overflow-wrap:anywhere;font-size:19px}
</style><small>DIGITAL GOLD &nbsp; / &nbsp; LOCAL SIMULATION</small><h1></h1><pre></pre>"""


def show(page, title, output):
    page.goto("data:text/html;charset=utf-8," + urllib.parse.quote(STYLE))
    page.locator("h1").evaluate("(node,t)=>node.textContent=t", title)
    page.locator("pre").evaluate("(node,t)=>node.textContent=t", output)


def verify_ui(page, base, pause):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(base)
    page.fill("#user-id", USER)
    pause(2)
    page.click("#start")
    expect(page.locator("#send")).to_be_enabled()

    def chat(message, action):
        if message:
            page.fill("#message", message)
            pause(1)
        with page.expect_response(
            lambda r: r.url.endswith("/chat") and r.request.method == "POST"
        ) as outcome:
            if message:
                page.click("#send")
            else:
                page.locator("#messages button.primary:enabled").click()
        body = outcome.value.json()
        assert body["action"] == action, body
        expect(page.locator("#send")).to_be_enabled()
        pause(3)
        return body

    chat("Is gold a good investment right now?", "none")
    assert chat("₹10", "none")["data"]["grams"] == "0.0006"
    chat("buy it", "quote_created")
    page.reload()
    expect(page.locator("#messages button.primary:enabled")).to_have_count(1)
    chat(None, "purchase_confirmed")
    page.click('a[href="#sip"]')
    data = chat("SIP of Rs 100 daily", "sip_proposed")
    day = datetime.fromisoformat(data["data"]["first_due_date"]).date()
    chat(None, "sip_created")
    page.locator("#demo").scroll_into_view_if_needed()
    for index, i in enumerate((0, 1, 2, 2)):
        page.fill("#demo-date", (day + timedelta(days=i)).isoformat())
        pause(1)
        with page.expect_response("**/sips/run-due*") as outcome:
            page.click("#demo-run")
        state = outcome.value.json()["results"][0]["status"]
        assert state == ("ALREADY_DONE" if index == 3 else "SUCCESS"), state
        expect(page.locator("#transactions tbody tr")).to_have_count(i + 2)
        page.locator("#demo-results").scroll_into_view_if_needed()
        pause(3)
    page.click('a[href="#history"]')
    expect(page.locator("#total-amount")).to_have_text("₹310.00")
    expect(page.locator("#total-grams")).to_have_text("0.0198 g")
    expect(page.locator("#instalments tbody tr")).to_have_count(3)
    pause(4)
    page.locator("#instalments").scroll_into_view_if_needed()
    pause(3)
    chat("Pause my SIP", "sip_paused")
    chat("Can you explain how to resume my SIP?", "none")
    assert (
        page.request.get(base + "/users/" + USER + "/sips").json()["sips"][0]["status"]
        == "PAUSED"
    )
    assert not errors, errors


def run(page, folder, record):
    def pause(seconds):
        if record:
            page.wait_for_timeout(seconds * 1000)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    base = "http://127.0.0.1:" + port
    command = [
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        port,
        "--no-access-log",
    ]
    env = {
        **os.environ,
        "DATABASE_PATH": str(folder / "walk.db"),
        "LOG_PATH": str(folder / "app.jsonl"),
        "SIP_POLL_SECONDS": "0",
        "LLM_PROVIDER": "none",
        "ALLOW_TIME_TRAVEL": "true",
        "PRICE_SOURCE": "static",
        "GOLD_RATE_INR": "15000.00",
        "PRICE_FAILURE": "false",
        "MIN_ORDER_INR": "10.00",
        "MAX_ORDER_INR": "200000.00",
        "QUOTE_TTL_SECONDS": "300",
    }
    for k in ["GEMINI_API_KEY", "META_API_KEY", "OPENROUTER_API_KEY"]:
        env.pop(k, None)
    launch = "$ SIP_POLL_SECONDS=0 python " + " ".join(command)
    show(page, "Boot the API · manual dates for the demo", launch)
    pause(2)
    with (folder / "server.txt").open("w+") as server_log:
        server = subprocess.Popen(
            [sys.executable, *command],
            env=env,
            cwd=ROOT,
            stdout=server_log,
            stderr=subprocess.STDOUT,
        )
        tests = None
        try:
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError((folder / "server.txt").read_text()[-1500:])
                try:
                    with urllib.request.urlopen(base + "/health", timeout=2) as r:
                        health = json.load(r)
                    break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Health check timed out")
            assert health["status"] == "ok"
            output = (folder / "server.txt").read_text()
            show(
                page,
                "API ready",
                launch
                + "\n\n"
                + "\n".join(x for x in output.splitlines() if x.startswith("INFO:"))
                + "\n\nGET /health\n"
                + json.dumps(health, indent=2),
            )
            pause(3)
            if record:
                tests = subprocess.Popen(
                    [sys.executable, "-m", "pytest", "-q", "--tb=short"],
                    cwd=ROOT,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
            if not record:
                page.add_init_script("""
                    window.SpeechRecognition = class {
                        start() {
                            setTimeout(() => {
                                this.onresult({results: [[{transcript: "buy gold for 200"}]]});
                                this.onend();
                            }, 25);
                        }
                    };
                """)
            verify_ui(page, base, pause)
            if not record:
                before = page.request.get(base + "/users/" + USER + "/chat").json()
                page.click("#dictate")
                expect(page.locator("#message")).to_have_value("buy gold for 200")
                assert (
                    page.request.get(base + "/users/" + USER + "/chat").json() == before
                )
                page.fill("#message", "")
            trace_cmd = ["scripts/trace_user.py", USER, "--compact"]
            trace = subprocess.check_output(
                [sys.executable, *trace_cmd], cwd=ROOT, env=env, text=True
            )
            total = trace.splitlines()[-1]
            assert total == "TOTAL purchases=4 amount_inr=310.00 grams=0.0198", total
            events = [
                line
                for line in trace.splitlines()
                if line.split()[1]
                in {
                    "message_received",
                    "quote_created",
                    "purchase_confirmed",
                    "sip_created",
                    "instalment_success",
                    "sip_paused",
                }
            ]
            for start in range(0, len(events), 4):
                lines = events[start : start + 4]
                show(
                    page,
                    "One user · log excerpts in order",
                    "$ python "
                    + " ".join(trace_cmd)
                    + "\n\n"
                    + "\n\n".join(x for x in lines)
                    + "\n\n"
                    + total,
                )
                pause(7)
            print(total)
            if tests:
                show(
                    page,
                    "Checking the full test suite",
                    "$ python -m pytest -q --tb=short",
                )
                out = tests.communicate(timeout=130)[0]
                if tests.returncode:
                    raise RuntimeError(out[-2000:])
                show(
                    page,
                    "Regression suite",
                    "$ python -m pytest -q --tb=short\n\n" + out[-1400:],
                )
                print(out.splitlines()[-1])
                pause(6)
        finally:
            if tests and tests.poll() is None:
                tests.kill()
                tests.wait()
            server.terminate()
            server.wait(timeout=15)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", type=Path)
    options = parser.parse_args()
    if options.record and options.record.exists():
        parser.error("Choose a new output path")
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        started = time.monotonic()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        video = (
            {"record_video_dir": d, "record_video_size": SIZE} if options.record else {}
        )
        context = browser.new_context(
            viewport=SIZE, timezone_id="Asia/Kolkata", **video
        )
        page = context.new_page()
        source = page.video.path() if options.record else None
        try:
            run(page, Path(d), bool(options.record))
        finally:
            context.close()
            browser.close()
        if options.record:
            if time.monotonic() - started >= 298:
                raise RuntimeError("Recording ran over time")
            if not source or not source.is_file() or source.stat().st_size < 1024:
                raise RuntimeError(
                    "No screen capture. Check the Playwright FFmpeg installation."
                )
            shutil.copyfile(source, options.record)
            print(options.record)


if __name__ == "__main__":
    main()
