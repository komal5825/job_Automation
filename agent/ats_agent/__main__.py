"""ats-agent CLI.

  python -m ats_agent login --server https://api.example.com --token ats_agent_...
  python -m ats_agent browser      # open the agent's browser to sign in to portals yourself
  python -m ats_agent run          # work through queued applications (Ctrl+C to stop)
  python -m ats_agent pause | resume
"""
import argparse
import logging
from logging.handlers import RotatingFileHandler
import sys
import time

from ats_agent import __version__, config


def _setup_logging(cfg):
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = RotatingFileHandler(cfg.log_dir / "agent.log", maxBytes=1_000_000, backupCount=3)
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    log = logging.getLogger("ats_agent")
    log.setLevel(logging.INFO)
    log.addHandler(fh)
    log.addHandler(sh)


def _context(pw, cfg, headless=False):
    kw = dict(user_data_dir=str(cfg.browser_dir), headless=headless, accept_downloads=False,
              viewport={"width": 1280, "height": 900})
    try:
        return pw.chromium.launch_persistent_context(channel=cfg.browser_channel, **kw)
    except Exception:
        return pw.chromium.launch_persistent_context(**kw)  # bundled Chromium


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ats-agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("login", help="save server URL and agent token")
    lg.add_argument("--server", required=True)
    lg.add_argument("--token", required=True)
    sub.add_parser("browser", help="open the agent browser to sign in to job portals")
    rn = sub.add_parser("run", help="process queued applications")
    rn.add_argument("--once", action="store_true")
    sub.add_parser("pause")
    sub.add_parser("resume")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    cfg = config.load()

    if args.cmd == "login":
        cfg.server = args.server
        config.save(cfg)
        where = config.set_token(args.token)
        print(f"Saved. Token stored in {where}.")
        return 0
    if args.cmd == "pause":
        cfg.pause_file.parent.mkdir(parents=True, exist_ok=True)
        cfg.pause_file.touch()
        print("Paused. The agent finishes the current step and stops taking tasks.")
        return 0
    if args.cmd == "resume":
        cfg.pause_file.unlink(missing_ok=True)
        print("Resumed.")
        return 0

    token = config.get_token()
    if not token:
        print("Not logged in. Run: python -m ats_agent login --server URL --token TOKEN", file=sys.stderr)
        return 1
    from ats_agent.api import Api
    api = Api(cfg.server, token, cfg.outbox)

    if args.cmd == "status":
        hb = api.heartbeat()
        print(f"agent {__version__} | automation {'on' if hb['automation_enabled'] else 'off'} | mode {hb['submit_mode']}"
              f" | submitted today {hb['submitted_today']}/{hb['daily_limit']} | unsent reports {api.pending_reports}")
        return 0

    from playwright.sync_api import sync_playwright
    _setup_logging(cfg)
    with sync_playwright() as pw:
        ctx = _context(pw, cfg)
        if args.cmd == "browser":
            ctx.new_page().goto("about:blank")
            print("Sign in to the job sites you use in this window. Close it when done.")
            ctx.wait_for_event("close", timeout=0)
            return 0
        from ats_agent.runner import Runner
        runner = Runner(api, ctx, watch_seconds=cfg.watch_minutes * 60)
        logging.getLogger("ats_agent").info("agent %s started", __version__)
        try:
            while True:
                try:
                    runner.run_once(cfg.pause_file)
                except Exception as exc:  # network down etc.: keep going
                    logging.getLogger("ats_agent").warning("loop error: %s", type(exc).__name__)
                if args.once:
                    break
                time.sleep(cfg.poll_seconds)
        except KeyboardInterrupt:
            print("Stopping.")
        finally:
            ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
