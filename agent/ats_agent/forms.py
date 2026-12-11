"""Form filling for Greenhouse and Lever hosted application pages.

Rules (PRD 5.7): fill only from verified profile facts; never answer unknown or ambiguous questions; never tick
consent boxes for the user; never touch CAPTCHA/OTP. Anything required that we can't answer is reported so the
agent pauses and asks you.
"""
from dataclasses import dataclass, field
import re

PLATFORMS = {
    "greenhouse": {
        "form": "#application-form, form#application_form, #application form, form[action*='application'], form",
        "submit": "button[type=submit], input[type=submit]",
        "confirm_url": re.compile(r"/confirmation|/thank", re.I),
        "confirm_text": re.compile(r"thank you for applying|application (has been )?(received|submitted)", re.I),
    },
    "lever": {
        "form": "form#application-form, .application-form form, form[action*='apply'], form",
        "submit": "#btn-submit, button[type=submit]",
        "confirm_url": re.compile(r"/thanks", re.I),
        "confirm_text": re.compile(r"application submitted|thanks? (you )?for applying", re.I),
    },
}

# label regex -> profile key (order matters: first match wins)
TEXT_FIELDS = [
    (r"\bfirst\s*name|given name|^first$", "first_name"),
    (r"\blast\s*name|surname|family name|^last$", "last_name"),
    (r"^(full\s*)?name$|^your name$", "full_name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|contact number", "phone"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"website|portfolio|personal (site|url)", "website"),
    (r"current (company|employer|organi[sz]ation)|^company$|^org$", "current_company"),
    (r"^(current )?location$|^city$|where are you (based|located)", "location"),
]
RESUME = re.compile(r"resume|cv\b|curriculum", re.I)
AUTH_Q = re.compile(r"(legally )?(authori[sz]ed|eligible|permitted) to work", re.I)
SPONSOR_Q = re.compile(r"sponsor", re.I)

LABEL_JS = """el => {
  const clean = s => (s || '').replace(/\\s+/g, ' ').trim();
  let t = el.labels && el.labels.length ? el.labels[0].innerText : '';
  if (!t) t = el.getAttribute('aria-label') || '';
  if (!t && el.getAttribute('aria-labelledby')) {
    const l = document.getElementById(el.getAttribute('aria-labelledby')); if (l) t = l.innerText; }
  if (!t) { const q = el.closest('.application-question, .field, li, fieldset');
    if (q) { const l = q.querySelector('label, legend, .application-label, .text'); if (l) t = l.innerText; } }
  if (!t) t = el.getAttribute('placeholder') || el.getAttribute('name') || '';
  return clean(t);
}"""


@dataclass
class FillResult:
    filled: list[str] = field(default_factory=list)
    unanswered: list[str] = field(default_factory=list)  # required but no verified answer
    resume_uploaded: bool = False


def _norm(label: str) -> tuple[str, bool]:
    required = label.endswith(("*", "✱")) or "required" in label.lower()
    clean = re.sub(r"[*✱]|\(required\)|\(optional\)", "", label, flags=re.I).strip().rstrip(":").strip()
    return clean, required


def _yes_no(value) -> str | None:
    return None if value is None else ("yes" if value else "no")


def _auth_answer(label: str, profile: dict) -> str | None:
    wa = profile.get("work_authorization") or {}
    if SPONSOR_Q.search(label):
        return _yes_no(wa.get("requires_sponsorship"))
    if AUTH_Q.search(label):
        country = (wa.get("country") or "").lower()
        # Only answer if the question is about the country the user stated (or names none).
        names_country = re.search(r"\bin (the )?([A-Z][\w .]+)", label)
        if names_country and country and country not in names_country.group(2).lower():
            return None
        return _yes_no(wa.get("authorized")) if country or not names_country else None
    return None


def fill_form(form, profile: dict, resume_path: str) -> FillResult:
    res = FillResult()
    handled_radio_groups: set[str] = set()
    for el in form.locator("input, textarea, select").all():
        try:
            if not el.is_visible() and el.get_attribute("type") != "file":
                continue
            kind = (el.get_attribute("type") or el.evaluate("e => e.tagName.toLowerCase()")).lower()
            if kind in ("hidden", "submit", "button", "image", "reset"):
                continue
            label_raw = el.evaluate(LABEL_JS)
            label, star = _norm(label_raw)
            required = star or el.get_attribute("required") is not None or el.get_attribute("aria-required") == "true"

            if kind == "file":
                if RESUME.search(label) or RESUME.search(el.get_attribute("name") or "") or RESUME.search(el.get_attribute("id") or ""):
                    el.set_input_files(resume_path)
                    res.resume_uploaded = True
                    res.filled.append("Resume")
                elif required:
                    res.unanswered.append(label or "File upload")
                continue

            if kind == "radio":
                name = el.get_attribute("name") or label
                if name in handled_radio_groups:
                    continue
                handled_radio_groups.add(name)
                q = el.evaluate("e => (e.closest('fieldset, .application-question, .field') || e.parentElement).innerText")
                answer = _auth_answer(q, profile)
                if answer:
                    opts = form.locator(f"input[type=radio][name='{name}']")
                    for i in range(opts.count()):
                        o = opts.nth(i)
                        if o.evaluate(LABEL_JS).lower().startswith(answer) or (o.get_attribute("value") or "").lower() == answer:
                            o.check()
                            res.filled.append(_norm(q.splitlines()[0])[0])
                            break
                    else:
                        res.unanswered.append(_norm(q.splitlines()[0])[0])
                elif required or re.search(r"\*", q):
                    res.unanswered.append(_norm(q.splitlines()[0])[0])
                continue

            if kind == "checkbox":
                if required and not el.is_checked():
                    res.unanswered.append(label or "Checkbox")  # consent etc.: the user decides
                continue

            if kind == "select":
                if el.input_value():
                    continue
                answer = _auth_answer(label, profile)
                if answer:
                    opts = el.locator("option").all_inner_texts()
                    match = next((o for o in opts if o.strip().lower().startswith(answer)), None)
                    if match:
                        el.select_option(label=match)
                        res.filled.append(label)
                        continue
                if required:
                    res.unanswered.append(label)
                continue

            # text-like
            if el.input_value():
                continue
            key = next((k for rx, k in TEXT_FIELDS if re.search(rx, label, re.I)), None)
            value = profile.get(key) if key else None
            if value:
                el.fill(str(value))
                res.filled.append(label)
            elif required:
                res.unanswered.append(label)
        except Exception:  # one odd field must not break the whole form; it'll be caught by validation
            continue
    return res


# ------------------------------------------------------------------ page state detection

CHALLENGE_FRAMES = re.compile(r"recaptcha/api2/bframe|recaptcha/api2/anchor|hcaptcha\.com|challenges\.cloudflare\.com", re.I)


def captcha_visible(page) -> bool:
    for f in page.frames:
        if f.url and CHALLENGE_FRAMES.search(f.url):
            try:
                el = f.frame_element()
                box = el.bounding_box()
                in_badge = el.evaluate("e => !!e.closest('.grecaptcha-badge')")
                if box and box["width"] > 60 and box["height"] > 60 and not in_badge and el.is_visible():
                    return True
            except Exception:
                continue
    return page.locator(".g-recaptcha:visible, .h-captcha:visible, [data-captcha]:visible, #captcha:visible").count() > 0


def login_or_otp(page) -> str | None:
    if page.locator("input[type=password]:visible").count():
        return "login_required"
    text = page.locator("body").inner_text(timeout=5000)[:5000]
    if re.search(r"verification code|one[- ]time (pass)?code|\bOTP\b|enter the code we sent", text, re.I):
        return "otp"
    return None


def confirmation(page, platform: str) -> str | None:
    p = PLATFORMS[platform]
    try:
        text = page.locator("body").inner_text(timeout=3000)
    except Exception:
        return None
    m = p["confirm_text"].search(text)
    if m and (p["confirm_url"].search(page.url) or page.locator("form input:visible").count() == 0):
        return m.group(0)
    return None


def validation_errors(form) -> list[str]:
    errs = form.locator("[aria-invalid=true]:visible, .error:visible, .field-error:visible, .error-message:visible")
    return [e.strip() for e in errs.all_inner_texts() if e.strip()][:5] or (["Some fields are invalid"] if errs.count() else [])
