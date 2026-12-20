# Facebook Story Automation (v2, flat layout)

Mobile dashboard + auto publisher. Ek post/story/link sab added Pages par ya
sirf active Page par schedule hota hai.

**Cookies/password wala login is tool mein nahi hai.** Account official
**Login with Facebook** se add hota hai, aur Page token sirf GitHub Secrets
mein aap khud dalte hain — chat ya code mein kabhi nahi.

## Files (sab root mein, flat)

| File | Kaam |
|---|---|
| `index.html` | Mobile dashboard (GitHub Pages) |
| `publisher.py` | Schedule parh kar due slots publish karta hai |
| `render.py` | Story image 1080x1920, upar/neeche 250px safe zone |
| `schedule.json` | Slots (time Asia/Karachi, page_id, secret_name) |
| `templates.json` | Story template (headline/subtext/CTA) |
| `story-automation.yml` | Auto-runner workflow (har 15 minute) |
| `state.json`, `logs/last_run.json` | Duplicate rok + run log (auto bante hain) |

## Step by step setup

1. **Repo banayein** GitHub par (public), ye sab files root mein upload karein.
2. **Pages on karein:** repo Settings → Pages → Deploy from a branch →
   `main`, `/ (root)` → Save. Dashboard link milega:
   `https://<username>.github.io/<repo>/`
3. **Workflow lagayein:** repo Actions tab → "set up a workflow yourself" →
   `story-automation.yml` ka content paste karke commit karein.
   (Mobile par folder banana mushkil hota hai, is liye Actions tab wala tareeqa.)
4. **Meta App ID:** developers.facebook.com par app banayein, App ID dashboard
   mein dalen. Phir har account par **Login with Facebook** se Page select karein.
5. **Page token Secrets mein:** repo Settings → Secrets and variables →
   Actions → New repository secret. Naam dashboard wala rakhein
   (`PAGE_TOKEN_1`, dusre Page ke liye `PAGE_TOKEN_2`, ... `PAGE_TOKEN_5` tak).
   Token value sirf wahan dalen.
6. **Schedule banayein:** dashboard mein account add karein, Broadcast section
   mein "Sab added accounts/pages par" ya "Sirf active account par" chunein,
   time set karke **schedule.json export** karein aur repo mein replace karein.
   `schedule.json` mein example Page ID `123456789012345` hai — apni asal
   Page ID dalen.
7. **Pehle dry-run:** Actions tab → workflow → Run workflow → dry_run `true`.
   Log mein `dry_run_ready` aur rendered story check karein, kuch publish nahi hoga.
8. **Live:** sab theek ho to dry_run `false` se chalain / schedule mein
   `"dry_run": false` karein. Phir har 15 minute due slot khud publish hoga.

## Honest limits

- **Post + link:** official Graph API se publish hota hai.
- **Story:** Graph API photo-story endpoint permission-dependent hai.
  Permission/token na ho to log mein `failed_auth` aayega — fake publish
  nahi hoga, cookie fallback nahi hai.
- **Reel:** video upload session + permission chahiye; abhi publisher
  `unsupported` log karta hai, jhooti kamyabi nahi dikhata.
- Personal profile par automation Graph API se nahi hoti, sirf Pages.

## Safety rules (code mein)

- Dry-run default hai; live ke liye token + dry_run false dono chahiye.
- Template ke `{{placeholders}}` khaali hon to slot `failed_validation`, publish nahi.
- Ek slot ek Page par dobara publish nahi hota (idempotency, `state.json`).
- Network/5xx par retry 15s/45s/120s; 429 par Retry-After; auth/validation
  error par retry nahi.
- Har run ka result `logs/last_run.json` mein.
