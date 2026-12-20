#!/usr/bin/env python3
"""
Facebook Story/Post automation publisher (flat layout).
Official Graph API only. Page tokens come from environment / GitHub Secrets
(PAGE_TOKEN_1 .. PAGE_TOKEN_5). No cookies, no passwords, ever.
Dry-run by default: nothing publishes until dry_run is false AND a token exists.
"""
import argparse, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
GRAPH = "https://graph.facebook.com/v21.0"
PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
# Retry policy: transient 5xx/network -> 15s, 45s, 120s (max 3).
# 429 -> wait Retry-After (capped 300s, max 2). Auth/validation -> no retry.
RETRY_DELAYS = [float(x) for x in os.environ.get("RETRY_DELAYS", "15,45,120").split(",") if x]

def load_json(name, default):
    p = os.path.join(BASE, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def save_json(name, data):
    p = os.path.join(BASE, name)
    os.makedirs(os.path.dirname(p) or BASE, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None

def fill(template_text, variables):
    return PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), "")), template_text or "")

def validate(slot, templates):
    """Return (error_or_None, template_or_None, caption)."""
    tpl = templates.get(slot.get("template_id"))
    ctype = slot.get("content_type", "story")
    if ctype == "story" and not tpl:
        return f"template not found: {slot.get('template_id')}", None, ""
    variables = slot.get("variables", {}) or {}
    needed = set()
    if tpl:
        needed |= set(PLACEHOLDER.findall(tpl.get("caption_template", "")))
        needed |= set(PLACEHOLDER.findall(json.dumps(tpl.get("stickers", {}))))
    if ctype == "story":
        needed |= {"headline", "subtext"}
    missing = [k for k in sorted(needed) if not str(variables.get(k, "")).strip()]
    if missing:
        return f"missing variables: {', '.join(missing)}", tpl, ""
    if not slot.get("page_id") or slot["page_id"] == "YOUR_PAGE_ID":
        return "page_id missing/placeholder", tpl, ""
    if parse_time(slot.get("scheduled_at")) is None:
        return "scheduled_at invalid", tpl, ""
    media = slot.get("media_asset")
    if media and not str(media).startswith("http") and not os.path.exists(os.path.join(BASE, media)):
        return f"media_asset not found: {media}", tpl, ""
    caption = slot.get("caption") or (fill(tpl.get("caption_template", ""), variables) if tpl else "")
    if "{{" in caption:
        return "unresolved placeholder in caption", tpl, ""
    return None, tpl, caption

def graph_post(path, params, token):
    """POST to Graph API with retry policy. Returns (ok, data_or_error, status)."""
    params = dict(params, access_token=token)
    data = urllib.parse.urlencode(params).encode()
    attempt, rate_retries = 0, 0
    while True:
        attempt += 1
        try:
            req = urllib.request.Request(f"{GRAPH}/{path}", data=data, method="POST")
            with urllib.request.urlopen(req, timeout=60) as r:
                return True, json.loads(r.read().decode()), attempt
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:500]
            if e.code in (400, 401, 403):
                return False, f"failed_auth HTTP {e.code}: {body}", attempt  # no retry
            if e.code == 429 and rate_retries < 2:
                wait = min(float(e.headers.get("Retry-After", 60) or 60), 300)
                rate_retries += 1; time.sleep(wait); continue
            if e.code >= 500 and attempt <= len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt - 1]); continue
            return False, f"HTTP {e.code}: {body}", attempt
        except Exception as e:  # network transient
            if attempt <= len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt - 1]); continue
            return False, f"network error: {e}", attempt

def publish(slot, caption, rendered_path, token):
    ctype = slot.get("content_type", "story")
    page = slot["page_id"]
    if ctype == "post":
        params = {"message": caption}
        if slot.get("link_url"):
            params["link"] = slot["link_url"]
        return graph_post(f"{page}/feed", params, token)
    if ctype == "story":
        # Photo story: upload unpublished photo, then publish as story.
        # Permission-dependent; on 400/401/403 we log failed_auth, no fallback.
        if not rendered_path or not os.path.exists(rendered_path):
            return False, "rendered story image missing", 0
        # Multipart upload via urllib
        boundary = "----fbstoryboundary"
        with open(rendered_path, "rb") as f:
            img = f.read()
        body = b""
        for name, val in [("published", "false"), ("access_token", token)]:
            body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode()
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"; "
                 f"filename=\"story.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n").encode() + img + f"\r\n--{boundary}--\r\n".encode()
        try:
            req = urllib.request.Request(f"{GRAPH}/{page}/photos", data=body, method="POST",
                                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                photo_id = json.loads(r.read().decode()).get("id")
        except urllib.error.HTTPError as e:
            return False, f"failed_auth HTTP {e.code}: {e.read().decode(errors='replace')[:400]}", 1
        except Exception as e:
            return False, f"network error: {e}", 1
        if not photo_id:
            return False, "photo upload returned no id", 1
        return graph_post(f"{page}/photo_stories", {"photo_id": photo_id}, token)
    if ctype == "reel":
        return False, "unsupported: reel publishing needs video upload session + permission; not faked", 0
    return False, f"unknown content_type: {ctype}", 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="force dry-run")
    ap.add_argument("--live", action="store_true", help="allow live publish (still needs token)")
    ap.add_argument("--all", action="store_true", help="process all pending slots, ignore due time (testing)")
    ap.add_argument("--now", default=None, help="ISO time override for testing")
    args = ap.parse_args()

    schedule = load_json("schedule.json", {"slots": []})
    templates = {t["template_id"]: t for t in load_json("templates.json", {"templates": []}).get("templates", [])}
    state = load_json("state.json", {"published": {}})
    dry_run = True
    if args.live and not args.dry_run:
        dry_run = bool(schedule.get("dry_run", True)) and os.environ.get("DRY_RUN", "").lower() not in ("false", "0")
        if os.environ.get("DRY_RUN", "").lower() in ("false", "0"):
            dry_run = False
    now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    run = {"run_id": now.strftime("%Y%m%dT%H%M%SZ"), "started_at": now.isoformat(),
           "timezone": schedule.get("timezone", "Asia/Karachi"), "dry_run": dry_run,
           "total_slots": len(schedule.get("slots", [])), "results": []}
    counts = {"succeeded": 0, "failed": 0, "skipped": 0}

    for slot in schedule.get("slots", []):
        sid = slot.get("slot_id", "?")
        key = f"{sid}@{slot.get('page_id', '')}"
        entry = {"slot_id": sid, "template_id": slot.get("template_id"),
                 "content_type": slot.get("content_type", "story"),
                 "page_id": slot.get("page_id"), "account_name": slot.get("account_name"),
                 "secret_name": slot.get("secret_name", "PAGE_TOKEN_1")}
        if slot.get("status") in ("published", "failed_permanent", "paused"):
            entry.update(status="skipped", error=f"status={slot.get('status')}"); counts["skipped"] += 1
            run["results"].append(entry); continue
        if key in state["published"]:
            entry.update(status="skipped_duplicate", error="already published (idempotency)")
            counts["skipped"] += 1; run["results"].append(entry); continue
        due = parse_time(slot.get("scheduled_at"))
        if not args.all and due and due > now:
            entry.update(status="skipped_not_due", scheduled_at=slot.get("scheduled_at"))
            counts["skipped"] += 1; run["results"].append(entry); continue
        error, tpl, caption = validate(slot, templates)
        if error:
            entry.update(status="failed_validation", error=error); counts["failed"] += 1
            run["results"].append(entry); continue
        rendered = None
        if entry["content_type"] == "story":
            from render import render
            rendered = os.path.join(BASE, "output", f"{sid}_final.jpg")
            render(slot, tpl or {"layout": {}}, rendered)
            from PIL import Image
            with Image.open(rendered) as im:
                assert im.size == (1080, 1920), f"render size {im.size}"
            entry["rendered"] = os.path.relpath(rendered, BASE)
        entry["caption"] = caption
        if dry_run:
            entry.update(status="dry_run_ready", attempts=0, error=None)
            counts["succeeded"] += 1; run["results"].append(entry); continue
        token = os.environ.get(entry["secret_name"], "")
        if not token:
            entry.update(status="failed_auth", attempts=0,
                         error=f"secret {entry['secret_name']} not set in GitHub Secrets")
            counts["failed"] += 1; run["results"].append(entry); continue
        ok, result, attempts = publish(slot, caption, rendered, token)
        entry["attempts"] = attempts
        if ok:
            entry.update(status="published", story_id=result.get("id") or result.get("post_id"),
                         published_at=datetime.now(timezone.utc).isoformat(), error=None)
            state["published"][key] = entry
            counts["succeeded"] += 1
        else:
            entry.update(status="failed_auth" if "failed_auth" in str(result) else "failed",
                         error=str(result))
            counts["failed"] += 1
        run["results"].append(entry)

    run.update(counts)
    save_json(os.path.join("logs", "last_run.json"), run)
    save_json("state.json", state)
    print(json.dumps(run, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
