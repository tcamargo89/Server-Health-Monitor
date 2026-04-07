#!/usr/bin/env python3
"""
Server Health Monitor
---------------------
Script that checks server health (CPU, memory, disk, network, services)
and sends alerts via Telegram, Slack, or email when thresholds are exceeded.

Usage:
    python health_monitor.py              # Run all checks once
    python health_monitor.py --watch 60   # Run every 60 seconds
    python health_monitor.py --report     # Generate HTML report
"""

import argparse
import datetime
import json
import logging
import os
import shutil
import smtplib
import socket
import sys
import time
from email.mime.text import MIMEText
from pathlib import Path

try:
    import psutil
except ImportError:
    sys.exit(
        "psutil is required. Install it with: pip install psutil"
    )

try:
    import requests
except ImportError:
    requests = None

# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

DEFAULT_CONFIG = {
    "checks": {
        "cpu_threshold": 85,
        "memory_threshold": 85,
        "disk_threshold": 90,
        "disk_partitions": ["/"],
        "network_check": True,
        "load_average_check": True,
        "running_processes_check": True,
        "custom_services": [],
    },
    "alerting": {
        "telegram": {"enabled": False, "bot_token": "", "chat_id": ""},
        "email": {
            "enabled": False,
            "smtp_server": "smtp.gmail.com",
            "smtp_port": 587,
            "sender": "",
            "password": "",
            "recipient": "",
        },
        "slack": {"enabled": False, "webhook_url": ""},
        "log_file": {"enabled": True, "path": "health.log"},
    },
    "report": {"generate_html": True, "output_dir": "reports/"},
}


def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            config = json.load(f)
        # merge missing keys from defaults
        _merge(DEFAULT_CONFIG, config)
        return DEFAULT_CONFIG
    return DEFAULT_CONFIG


def _merge(defaults, user):
    for k, v in user.items():
        if k in defaults and isinstance(defaults[k], dict) and isinstance(v, dict):
            _merge(defaults[k], v)
        else:
            defaults[k] = v


config = load_config()

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

logger = logging.getLogger("health_monitor")
logger.setLevel(logging.INFO)
_formatter = logging.Formatter(
    "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"
)

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(_formatter)
logger.addHandler(console_handler)

if config["alerting"]["log_file"]["enabled"]:
    file_handler = logging.FileHandler(config["alerting"]["log_file"]["path"])
    file_handler.setFormatter(_formatter)
    logger.addHandler(file_handler)

# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def check_cpu():
    """Return CPU usage percent and status."""
    usage = psutil.cpu_percent(interval=1)
    threshold = config["checks"]["cpu_threshold"]
    status = "CRITICAL" if usage >= threshold else "OK"
    return {"check": "CPU Usage", "value": f"{usage:.1f}%", "threshold": f"{threshold}%", "status": status}


def check_memory():
    """Return memory usage percent and status."""
    mem = psutil.virtual_memory()
    threshold = config["checks"]["memory_threshold"]
    status = "CRITICAL" if mem.percent >= threshold else "OK"
    return {"check": "Memory Usage", "value": f"{mem.percent:.1f}%", "threshold": f"{threshold}%", "status": status}


def check_disk():
    """Return disk usage for configured partitions."""
    results = []
    threshold = config["checks"]["disk_threshold"]
    for part in config["checks"].get("disk_partitions", ["/"]):
        usage = psutil.disk_usage(part)
        pct = usage.percent
        status = "CRITICAL" if pct >= threshold else "OK"
        results.append({
            "check": f"Disk {part}",
            "value": f"{pct:.1f}% ({_human_bytes(usage.used)}/{_human_bytes(usage.total)})",
            "threshold": f"{threshold}%",
            "status": status,
        })
    return results


def check_load_average():
    """Return 1/5/15 min load average."""
    if not config["checks"].get("load_average_check"):
        return []
    load1, load5, load15 = os.getloadavg()
    cpu_count = psutil.cpu_count()
    return [
        {
            "check": "Load Avg (1/5/15 min)",
            "value": f"{load1:.2f} / {load5:.2f} / {load15:.2f}",
            "threshold": f"CPU count: {cpu_count}",
            "status": "OK",
        }
    ]


def check_processes():
    """Return running process count."""
    if not config["checks"].get("running_processes_check"):
        return []
    count = len(psutil.pids())
    return [
        {
            "check": "Running Processes",
            "value": str(count),
            "threshold": "-",
            "status": "OK",
        }
    ]


def check_network():
    """Check connectivity and network interface status."""
    if not config["checks"].get("network_check"):
        return []
    results = []
    targets = [("8.8.8.8", 53), ("dns.google", 443)]
    for host, port in targets:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect((host, port))
            sock.close()
            results.append({"check": f"Network: {host}:{port}", "value": "Connected", "threshold": "-", "status": "OK"})
        except (socket.error, OSError) as e:
            results.append({"check": f"Network: {host}:{port}", "value": str(e), "threshold": "-", "status": "CRITICAL"})
    return results


def check_services():
    """Check if custom configured services are running (Linux only)."""
    services = config["checks"].get("custom_services", [])
    if not services or sys.platform != "linux":
        return []
    results = []
    for svc in services:
        try:
            status_code = os.system(f"systemctl is-active --quiet {svc}")
            running = status_code == 0
            results.append({
                "check": f"Service: {svc}",
                "value": "Running" if running else "Stopped",
                "threshold": "-",
                "status": "OK" if running else "CRITICAL",
            })
        except Exception as e:
            results.append({
                "check": f"Service: {svc}",
                "value": str(e),
                "threshold": "-",
                "status": "CRITICAL",
            })
    return results


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _human_bytes(nbytes):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if nbytes < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} PB"


def run_all_checks():
    results = []
    results.append(check_cpu())
    results.append(check_memory())
    results.extend(check_disk())
    results.extend(check_load_average())
    results.extend(check_processes())
    results.extend(check_network())
    results.extend(check_services())
    return results


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------


def send_alerts(results):
    criticals = [r for r in results if r.get("status") == "CRITICAL"]
    if not criticals:
        return

    summary_lines = []
    for r in criticals:
        summary_lines.append(f"  [{r['status']}] {r['check']}: {r['value']} (threshold: {r['threshold']})")

    message = "\n".join([
        f"[ALERT] Server Health — {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"Critical checks: {len(criticals)}",
        "",
        *summary_lines,
    ])

    alert_cfg = config["alerting"]

    # Telegram
    if alert_cfg["telegram"]["enabled"] and requests is not None:
        token = alert_cfg["telegram"]["bot_token"]
        chat_id = alert_cfg["telegram"]["chat_id"]
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            requests.post(url, json={"chat_id": chat_id, "text": message}, timeout=10)
            logger.info("Alert sent to Telegram")
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")

    # Slack
    if alert_cfg["slack"]["enabled"] and requests is not None:
        webhook = alert_cfg["slack"]["webhook_url"]
        try:
            requests.post(
                webhook,
                json={"text": message.replace("\n", "\\n")},
                timeout=10,
                headers={"Content-Type": "application/json"},
            )
            logger.info("Alert sent to Slack")
        except Exception as e:
            logger.error(f"Failed to send Slack alert: {e}")

    # Email
    if alert_cfg["email"]["enabled"]:
        try:
            msg = MIMEText(message)
            msg["Subject"] = f"[ALERT] Server Health — {socket.gethostname()}"
            msg["From"] = alert_cfg["email"]["sender"]
            msg["To"] = alert_cfg["email"]["recipient"]
            with smtplib.SMTP(alert_cfg["email"]["smtp_server"], alert_cfg["email"]["smtp_port"]) as server:
                server.starttls()
                server.login(alert_cfg["email"]["sender"], alert_cfg["email"]["password"])
                server.sendmail(msg["From"], [msg["To"]], msg.as_string())
            logger.info("Alert sent via email")
        except Exception as e:
            logger.error(f"Failed to send email alert: {e}")


# ---------------------------------------------------------------------------
# HTML Report
# ---------------------------------------------------------------------------


def generate_report(results):
    output_dir = config["report"]["output_dir"]
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    hostname = socket.gethostname()
    filename = os.path.join(output_dir, f"report_{timestamp}.html")

    status_icon = {"OK": "&#10004;", "CRITICAL": "&#10060;"}
    status_color = {"OK": "#4CAF50", "CRITICAL": "#f44336"}

    rows = ""
    for r in results:
        color = status_color.get(r["status"], "#999")
        icon = status_icon.get(r["status"], "?")
        rows += f"""
        <tr>
            <td style="padding:8px 12px;">{icon}</td>
            <td style="padding:8px 12px;font-weight:600;">{r['check']}</td>
            <td style="padding:8px 12px;font-family:monospace;">{r['value']}</td>
            <td style="padding:8px 12px;font-family:monospace;">{r['threshold']}</td>
            <td style="padding:8px 12px;color:{color};font-weight:700;">{r['status']}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Health Report — {hostname}</title>
<style>
body{{font-family:'Segoe UI',sans-serif;background:#1a1a2e;color:#eee;padding:2rem}}
h1{{color:#BFA181}}
table{{border-collapse:collapse;width:100%;max-width:800px;margin-top:1.5rem;background:#16213e;border-radius:8px;overflow:hidden}}
th{{background:#0f3460;text-align:left;padding:12px;font-size:0.8rem;text-transform:uppercase;letter-spacing:1px}}
tr{{border-bottom:1px solid #2a2a4a}}
.meta{{font-size:0.85rem;color:#999;margin-bottom:1rem}}
</style></head><body>
<h1>Server Health Report</h1>
<p class="meta">Host: {hostname} | Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
<table>
<tr><th></th><th>Check</th><th>Value</th><th>Threshold</th><th>Status</th></tr>
{rows}
</table></body></html>"""

    with open(filename, "w") as f:
        f.write(html)
    logger.info(f"Report saved: {filename}")
    return filename


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="Server Health Monitor")
    parser.add_argument("--watch", type=int, metavar="SECONDS", help="Run in watch mode every N seconds")
    parser.add_argument("--report", action="store_true", help="Generate HTML report after checks")
    args = parser.parse_args()

    logger.info(f"Server Health Monitor started on {socket.gethostname()}")

    try:
        while True:
            results = run_all_checks()

            for r in results:
                logger.info(f"[{r['status']}] {r['check']}: {r['value']}")

            send_alerts(results)

            if args.report:
                generate_report(results)

            if not args.watch:
                break

            time.sleep(args.watch)
    except KeyboardInterrupt:
        logger.info("Interrupted. Exiting.")
        sys.exit(0)


if __name__ == "__main__":
    main()
