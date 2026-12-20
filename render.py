#!/usr/bin/env python3
"""Story renderer: 1080x1920 (9:16), top/bottom 250px safe zones."""
import argparse, json, os, textwrap
from PIL import Image, ImageDraw, ImageFont

W, H, SAFE = 1080, 1920, 250
BASE = os.path.dirname(os.path.abspath(__file__))

def font(size, bold=True):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def hex2rgb(h, default=(15, 42, 92)):
    try:
        h = h.lstrip("#"); return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
    except Exception:
        return default

def background(media, bg_color):
    if media:
        path = media if os.path.isabs(media) else os.path.join(BASE, media)
        if os.path.exists(path):
            im = Image.open(path).convert("RGB")
            scale = max(W / im.width, H / im.height)
            im = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1))
            x, y = (im.width - W) // 2, (im.height - H) // 2
            return im.crop((x, y, x + W, y + H))
    top, bot = hex2rgb(bg_color), (5, 12, 30)
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    return im

def wrap(draw, text, fnt, max_w):
    lines = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for w in words:
            trial = (cur + " " + w).strip()
            if draw.textlength(trial, font=fnt) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur); cur = w
        if cur: lines.append(cur)
    return lines

def render(slot, template, out_path):
    v = slot.get("variables", {})
    layout = template.get("layout", {})
    im = background(slot.get("media_asset"), layout.get("background_color", "#0f2a5c"))
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, int(255 * float(layout.get("overlay_opacity", 0.35)))))
    im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(im)
    accent = hex2rgb(layout.get("accent_color", "#1877F2"), (24, 119, 242))
    text_color = hex2rgb(layout.get("text_color", "#FFFFFF"), (255, 255, 255))
    max_w = W - 160
    headline_f, sub_f, cta_f = font(92), font(52, bold=False), font(48)
    h_lines = wrap(d, v.get("headline", ""), headline_f, max_w)
    s_lines = wrap(d, v.get("subtext", ""), sub_f, max_w)
    block_h = len(h_lines) * 112 + 40 + len(s_lines) * 68
    y = max(SAFE, (H - block_h) // 2)
    d.rounded_rectangle([80, y - 46, 80 + 120, y - 30], radius=8, fill=accent)
    for line in h_lines:
        d.text(((W - d.textlength(line, font=headline_f)) / 2, y), line, font=headline_f, fill=text_color)
        y += 112
    y += 40
    for line in s_lines:
        d.text(((W - d.textlength(line, font=sub_f)) / 2, y), line, font=sub_f, fill=text_color)
        y += 68
    cta = v.get("cta_text", "").strip()
    if cta:
        tw = d.textlength(cta, font=cta_f)
        cy = min(H - SAFE - 110, y + 90)
        d.rounded_rectangle([(W - tw) / 2 - 56, cy, (W + tw) / 2 + 56, cy + 104], radius=52, fill=accent)
        d.text(((W - tw) / 2, cy + 26), cta, font=cta_f, fill=(255, 255, 255))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    im.save(out_path, "JPEG", quality=90)
    return out_path

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--headline", default="Start Strong Today")
    ap.add_argument("--subtext", default="Consistency beats intensity.")
    ap.add_argument("--cta", default="Learn More")
    ap.add_argument("--media", default=None)
    ap.add_argument("--out", default=os.path.join(BASE, "output", "preview_final.jpg"))
    a = ap.parse_args()
    slot = {"variables": {"headline": a.headline, "subtext": a.subtext, "cta_text": a.cta},
            "media_asset": a.media}
    print(render(slot, {"layout": {}}, a.out))
