import os, sys, re, time, stat, platform, zipfile, shutil, ssl, subprocess, random, threading, traceback
import urllib.request, urllib.error
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait

try:
    import certifi
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
except Exception:
    ssl_ctx = ssl.create_default_context()

FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    RES = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    if sys.platform.startswith("win"):
        PARENT = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "FluentUBot")
    elif sys.platform == "darwin":
        PARENT = os.path.expanduser("~/Library/Application Support/FluentUBot")
    else:
        PARENT = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "fluentubot")
    BASE = os.path.join(PARENT, "app")
else:
    RES = os.path.dirname(os.path.abspath(__file__))
    BASE = RES
    PARENT = os.path.dirname(BASE)
PROFILE = os.path.join(PARENT, "chrome-profile")
LOG_PATH = os.path.join(PARENT, "fluentubot.log")
os.makedirs(PARENT, exist_ok=True)


APP_VERSION = "1.0.19"
INSTALLER_API = 99

DELAY_MIN = 0.8
DELAY_MAX = 3
KNOW_DELAY = 0.3

VERSION = "153.0.8010.52"
DL_URL = "https://storage.googleapis.com/chrome-for-testing-public/{v}/{p}/{name}-{p}.zip"

log = print
ask_open = None
ask_mc = None
stop = None
driver = None

SYSTEM_BROWSER = False
system = platform.system()
machine = platform.machine().lower()
arm = machine in ("arm64", "aarch64")
if system == "Linux":
    if arm or machine.startswith("arm"):
        SYSTEM_BROWSER = True
        PLAT = "linux-arm"
    else:
        PLAT = "linux64"
elif system == "Darwin":
    PLAT = "mac-arm64" if arm else "mac-x64"
elif system == "Windows":
    PLAT = "win64" if sys.maxsize > 2**32 else "win32"
else:
    raise RuntimeError("niet ondersteund os: " + system)

IS_WIN = PLAT.startswith("win")
NOWIN = subprocess.CREATE_NO_WINDOW if IS_WIN else 0

if PLAT.startswith("mac"):
    CHROME_REL = os.path.join("Google Chrome for Testing.app", "Contents", "MacOS", "Google Chrome for Testing")
elif IS_WIN:
    CHROME_REL = "chrome.exe"
else:
    CHROME_REL = "chrome"

CHROME_DIR = os.path.join(PARENT, "chrome-" + PLAT)
DRIVER_DIR = os.path.join(PARENT, "chromedriver-" + PLAT)
CHROME_BIN = os.path.join(CHROME_DIR, CHROME_REL)
DRIVER_BIN = os.path.join(DRIVER_DIR, "chromedriver.exe" if IS_WIN else "chromedriver")

class Stopped(Exception):
    pass


def file_log(text):
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 1000000:
            old = LOG_PATH + ".old"
            if os.path.exists(old):
                os.remove(old)
            os.replace(LOG_PATH, old)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(text) + "\n")
    except Exception:
        pass


dbg = file_log


def tail_file(path, n):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except OSError:
        return []


def hook_threads():
    def hook(args):
        file_log("thread fout: " + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
    threading.excepthook = hook


def debug_info():
    try:
        file_log("==== sessie start ====")
        file_log("versie " + APP_VERSION + ", installer api " + str(INSTALLER_API))
        file_log("os " + platform.platform() + ", machine " + platform.machine())
        if system == "Darwin":
            file_log("macos " + platform.mac_ver()[0])
        file_log("python " + sys.version.split()[0] + ", frozen " + str(FROZEN))
        file_log("plat " + PLAT + ", systeem browser " + str(SYSTEM_BROWSER))
        file_log("BASE " + BASE)
        file_log("PARENT " + PARENT)
        file_log("chrome " + CHROME_BIN + " bestaat " + str(os.path.exists(CHROME_BIN)))
        file_log("driver " + DRIVER_BIN + " bestaat " + str(os.path.exists(DRIVER_BIN)))
        file_log("profiel " + PROFILE + " bestaat " + str(os.path.isdir(PROFILE)))
        file_log("wachttijd " + str(DELAY_MIN) + "-" + str(DELAY_MAX) + "s, leerscherm " + str(KNOW_DELAY) + "s")
    except Exception as e:
        file_log("debug info mislukt: " + type(e).__name__)


def log_versions():
    for path in (CHROME_BIN, DRIVER_BIN):
        if IS_WIN and path == CHROME_BIN:
            continue
        name = os.path.basename(path)
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL, creationflags=NOWIN)
            file_log("versie " + name + ": " + (out.stdout.strip() or out.stderr.strip()))
        except subprocess.TimeoutExpired:
            file_log("versie " + name + ": timeout na 15s")
        except Exception as e:
            file_log("versie " + name + " fout: " + type(e).__name__ + " " + str(e))
    if not IS_WIN:
        try:
            out = subprocess.run(["file", CHROME_BIN], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL)
            file_log("file: " + out.stdout.strip())
        except Exception:
            pass


def check():
    if stop.is_set():
        raise Stopped()


def pause(secs):
    end = time.time() + secs
    while time.time() < end:
        check()
        time.sleep(0.1)


def word_delay():
    lo = min(DELAY_MIN, DELAY_MAX)
    hi = max(DELAY_MIN, DELAY_MAX)
    pause(random.uniform(lo, hi))

def extract_zip(zip_path, dest):
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            target = os.path.join(dest, info.filename)
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                if os.path.lexists(target):
                    os.remove(target)
                os.symlink(zf.read(info).decode(), target)
                continue
            with zf.open(info) as src, open(target, "wb") as out:
                out.write(src.read())
            if mode:
                os.chmod(target, stat.S_IMODE(mode) | stat.S_IRUSR | stat.S_IWUSR)


def download(name, check_path):
    if os.path.exists(check_path):
        return
    url = DL_URL.format(v=VERSION, p=PLAT, name=name)
    zip_path = os.path.join(PARENT, name + "-" + PLAT + ".zip")
    log(name + " downloaden (eenmalig)...")

    try:
        resp = urllib.request.urlopen(url, context=ssl_ctx, timeout=60)
    except urllib.error.HTTPError as e:
        raise RuntimeError(
            "download mislukt (" + str(e.code) + "). versie " + VERSION + " bestaat misschien niet meer. "
            "zoek een nieuwe op https://googlechromelabs.github.io/chrome-for-testing/"
            "known-good-versions-with-downloads.json en pas VERSION aan in bot.py"
        )
    except urllib.error.URLError as e:
        raise RuntimeError("geen verbinding of certificaat probleem: " + str(e.reason))

    total = int(resp.headers.get("Content-Length") or 0)
    done = 0
    mark = 0
    with open(zip_path, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total > 0:
                pct = done * 100 // total
                if pct >= mark + 20:
                    mark = pct - pct % 20
                    log("  " + str(pct) + "%")
    resp.close()

    log(name + " uitpakken...")
    extract_zip(zip_path, PARENT)
    os.remove(zip_path)


def find_system_browser():
    browser = None
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        p = shutil.which(name)
        if p:
            browser = p
            break
    drv = None
    for name in ("chromedriver", "chromium-chromedriver"):
        p = shutil.which(name)
        if p:
            drv = p
            break
    if drv is None:
        for p in ("/usr/lib/chromium/chromedriver", "/usr/lib/chromium-browser/chromedriver", "/usr/lib64/chromium/chromedriver"):
            if os.path.exists(p):
                drv = p
                break
    return browser, drv


def ensure_browser():
    global CHROME_BIN, DRIVER_BIN
    if SYSTEM_BROWSER:
        browser, drv = find_system_browser()
        if not browser or not drv:
            raise RuntimeError(
                "chromium of chromedriver ontbreekt. installeer met: sudo apt install chromium chromium-driver "
                "(of: sudo apt install chromium-browser chromium-chromedriver)"
            )
        CHROME_BIN = browser
        DRIVER_BIN = drv
        return
    download("chrome", CHROME_BIN)
    download("chromedriver", DRIVER_BIN)
    if not IS_WIN:
        os.chmod(CHROME_BIN, 0o755)
        os.chmod(DRIVER_BIN, 0o755)
        helper = os.path.join(CHROME_DIR, "chrome_crashpad_handler")
        if os.path.exists(helper):
            os.chmod(helper, 0o755)


def alive():
    if driver is None:
        return False
    try:
        driver.title
        return True
    except Exception:
        return False


def clean_locks():
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        p = os.path.join(PROFILE, name)
        try:
            if os.path.lexists(p):
                os.remove(p)
        except OSError:
            pass


def kill_old_chrome():
    try:
        if IS_WIN:
            ps = (
                "Get-CimInstance Win32_Process -Filter \"name='chrome.exe'\" | "
                "Where-Object { $_.ExecutablePath -like '" + CHROME_DIR + "*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=NOWIN, timeout=20,
            )
        else:
            subprocess.run(["pkill", "-f", PROFILE], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except Exception as e:
        file_log("oude chrome opruimen mislukt: " + type(e).__name__)


def open_browser(url):
    global driver
    if not alive():
        ensure_browser()
        file_log("browser start, chrome " + CHROME_BIN)
        log_versions()
        opts = Options()
        opts.binary_location = CHROME_BIN
        opts.add_argument("--user-data-dir=" + PROFILE)
        opts.add_argument("--lang=nl")
        opts.add_argument("--force-device-scale-factor=1")
        opts.add_argument("--start-maximized")
        # voorkom dat chrome de pagina 'in slaap' zet als het venster niet actief/zichtbaar is
        opts.add_argument("--disable-background-timer-throttling")
        opts.add_argument("--disable-renderer-backgrounding")
        opts.add_argument("--disable-backgrounding-occluded-windows")
        opts.add_argument("--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling")
        if SYSTEM_BROWSER:
            opts.add_argument("--no-sandbox")
            opts.add_argument("--disable-dev-shm-usage")
        opts.add_experimental_option("prefs", {"intl.accept_languages": "nl,nl-NL,en"})
        last_err = None
        for attempt in range(2):
            file_log("poging " + str(attempt + 1))
            kill_old_chrome()
            clean_locks()
            time.sleep(1)
            service = Service(DRIVER_BIN, log_output=os.path.join(BASE, "chromedriver.log"))
            try:
                driver = webdriver.Chrome(service=service, options=opts)
                last_err = None
                break
            except Exception as e:
                driver = None
                last_err = e
                file_log("chrome start fout: " + type(e).__name__ + " " + str(e)[:600])
                for line in tail_file(os.path.join(BASE, "chromedriver.log"), 25):
                    file_log("  chromedriver.log: " + line.rstrip())
                log("chrome start mislukt, opnieuw proberen...")
        if last_err is not None:
            raise RuntimeError(
                "chrome starten mislukt. details in fluentubot.log (" + type(last_err).__name__ + ")"
            )
        try:
            driver.maximize_window()
        except Exception:
            pass
        focus_emulation()
        file_log("browser open")
    driver.get(url)


def close():
    global driver
    if driver is not None:
        try:
            driver.quit()
        except Exception:
            pass
        driver = None


def click(el):
    try:
        el.click()
    except StaleElementReferenceException:
        raise
    except Exception:
        driver.execute_script("arguments[0].click();", el)



# ================= activiteit simuleren =================
KEEPALIVE = True
_last_nudge = 0.0
_last_key = 0.0


def focus_emulation():
    """laat de pagina denken dat het venster focus heeft, ook als je ergens anders werkt."""
    try:
        driver.execute_cdp_cmd("Emulation.setFocusEmulationEnabled", {"enabled": True})
    except Exception as e:
        file_log("focus emulatie mislukt: " + type(e).__name__)


def nudge(force=False):
    """kleine muisbeweging (en soms een shift-toets) via echte browser-input, zodat fluentu niet denkt dat niemand er is."""
    global _last_nudge, _last_key
    if not KEEPALIVE or driver is None:
        return
    now = time.time()
    if not force and now - _last_nudge < random.uniform(4, 9):
        return
    _last_nudge = now
    try:
        x, y = random.randint(40, 500), random.randint(40, 300)
        driver.execute_cdp_cmd("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        if now - _last_key > random.uniform(25, 45):
            _last_key = now
            ev = {"key": "Shift", "code": "ShiftLeft", "windowsVirtualKeyCode": 16}
            driver.execute_cdp_cmd("Input.dispatchKeyEvent", dict(ev, type="rawKeyDown"))
            driver.execute_cdp_cmd("Input.dispatchKeyEvent", dict(ev, type="keyUp"))
    except Exception as e:
        file_log("nudge mislukt: " + type(e).__name__)


# ================= fluentu logic =================
KB_FILE = os.path.join(PARENT, "fluentu-kb.json")
DEBUG_DIR = os.path.join(PARENT, "debug")
STUCK_LIMIT = 8
MAX_RESTARTS = 500
ASK_UNKNOWN = False  # True = vraag de gebruiker i.p.v. 'weet niet' klikken

SEL = {
    "slide": "div.quiz-slide.quiz-current-slide",
    "slide_fallback": "div.boxed.quiz-container",
    "next": "#quiz-next-round button",
    "dont_know": "#quiz-do-not-know-btn button",
    "mc": "#selectAnswerButtons button.btn-answer",
    "order": ".buttons-block button[data-word]",
    "input": "input[type='text'], textarea",
    "letters": "#input-letters-container input.letter",
    "check": "#quiz-answer-btn button",
    "quiz_link": "a[href*='/learning/']",
    "restart": "a, button",
}
RESTART_RE = re.compile(r"practi[cs]e|oefen|again|opnieuw|restart|retry|quiz", re.I)

kb = {"defs": {}, "mem": {}, "fr2en": {}, "en2fr": {}}  # defs: "tags|definitie|woord"->woord, mem: vraag->antwoord, fr2en: zin->vertaling, en2fr: omgekeerd
dump_count = {}
reveal_fail = {}
stats = {}


def bump(name):
    stats[name] = stats.get(name, 0) + 1


# ---------- kennisbank ----------
def nrm(s):
    s = (s or "").lower().replace("\u2026", " ").replace("...", " ")
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u00a0", " ")
    return " ".join(s.split())


def sent_key(s):
    """zin -> sleutel zonder leestekens/hoofdletters. 'm\' as' en 'm\'as' worden gelijk."""
    s = nrm(s)
    s = re.sub(r"'\s+", "'", s)
    s = re.sub(r"[^\w']+", " ", s)
    return " ".join(s.split())


def tidy(s):
    """zin netjes maken om te typen: geen spatie voor leestekens of na apostrof."""
    s = (s or "").replace("\u2019", "'")
    s = re.sub(r"\s+([.,!?;:])", r"\1", s)
    s = re.sub(r"'\s+", "'", s)
    return " ".join(s.split()).rstrip(" ,;")


def hint_key(s):
    """definitie/hint -> sleutel waarbij de volgorde van (tags) niet uitmaakt."""
    s = nrm(s)
    tags = sorted(re.findall(r"\(([^)]*)\)", s))
    rest = nrm(re.sub(r"\([^)]*\)", " ", s))
    return ",".join(tags) + "|" + rest


def dkey(definition, word):
    return hint_key(definition) + "|" + nrm(word)


def find_defs(hint):
    """alle woorden die bij een hint passen, beste eerst. match op tekst, tags geven voorrang."""
    if not hint:
        return []
    hk = hint_key(hint)
    htags, hrest = hk.split("|", 1)
    hset = set(x for x in htags.split(",") if x)
    scored = []
    for dk, w in kb["defs"].items():
        parts = dk.split("|", 2)
        if len(parts) < 2:
            continue
        r2 = parts[1]
        if r2 == hrest or (min(len(r2), len(hrest)) >= 8 and (r2.startswith(hrest) or hrest.startswith(r2))):
            kset = set(x for x in parts[0].split(",") if x)
            score = len(hset & kset) - 0.01 * len(hset ^ kset) + (5 if r2 == hrest else 0)
            scored.append((score, w))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, w in scored:
        if w not in out:
            out.append(w)
    return out


def find_def(hint):
    r = find_defs(hint)
    return r[0] if r else None


def load_kb():
    for k in kb:
        kb[k].clear()
    if os.path.exists(KB_FILE):
        try:
            import json
            with open(KB_FILE, encoding="utf-8") as f:
                data = json.load(f)
            for k in kb:
                kb[k].update(data.get(k, {}))
            # oude sleutels omzetten naar "tags|definitie|woord"
            fixed = {}
            for k, v in kb["defs"].items():
                n = k.count("|")
                if n == 0:
                    k = hint_key(k) + "|" + nrm(v)
                elif n == 1:
                    k = k + "|" + nrm(v)
                fixed[k] = v
            kb["defs"] = fixed
            kb["fr2en"] = {sent_key(k): v for k, v in kb["fr2en"].items() if sent_key(k)}
            kb["en2fr"] = {sent_key(k): v for k, v in kb["en2fr"].items() if sent_key(k)}
        except Exception as e:
            file_log("kb lezen mislukt: " + type(e).__name__)


def save_kb():
    try:
        import json
        with open(KB_FILE, "w", encoding="utf-8") as f:
            json.dump(kb, f, ensure_ascii=False, indent=1)
    except Exception as e:
        file_log("kb opslaan mislukt: " + type(e).__name__)


def kb_size():
    load_kb()
    return len(kb["defs"]) + len(kb["mem"]) + len(kb["fr2en"])


def kb_reset():
    for k in kb:
        kb[k].clear()
    try:
        if os.path.exists(KB_FILE):
            os.remove(KB_FILE)
    except OSError:
        pass


# ---------- dom helpers ----------
def vis(css, root=None):
    out = []
    for el in (root or driver).find_elements(By.CSS_SELECTOR, css):
        try:
            if el.is_displayed():
                out.append(el)
        except StaleElementReferenceException:
            continue
    return out


def first(css, root=None):
    els = vis(css, root)
    return els[0] if els else None


def inner_text(el):
    return driver.execute_script("return arguments[0].innerText || ''", el)


def lines_of(el):
    return [l.strip() for l in inner_text(el).splitlines() if l.strip()]


def get_slide():
    return first(SEL["slide"]) or first(SEL["slide_fallback"])


def heading(slide):
    if slide is None:
        return ""
    try:
        return slide.find_element(By.CSS_SELECTOR, "h1").get_attribute("textContent").strip().lower()
    except NoSuchElementException:
        ls = lines_of(slide)
        return ls[0].lower() if ls else ""


def dump_debug(tag):
    n = dump_count[tag] = dump_count.get(tag, 0) + 1
    if n > 2:
        return
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        stem = os.path.join(DEBUG_DIR, tag + "-" + str(n))
        with open(stem + ".html", "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        driver.save_screenshot(stem + ".png")
        log("debug opgeslagen: " + tag + "-" + str(n) + " (knop 'Debugmap openen')")
    except Exception as e:
        file_log("dump mislukt: " + type(e).__name__)


# ---------- multiple choice ----------
GREEN_JS = """
const el = arguments[0];
const cls = (el.className || '') + ' ' + ((el.firstElementChild && el.firstElementChild.className) || '');
return [cls, getComputedStyle(el).backgroundColor];
"""


def mc_label(btn):
    try:
        return btn.find_element(By.CSS_SELECTOR, "label").get_attribute("textContent").strip()
    except NoSuchElementException:
        return (btn.get_attribute("textContent") or "").strip()


def is_green(btn):
    cls, bg = driver.execute_script(GREEN_JS, btn)
    if re.search(r"correct|right|success|green", str(cls), re.I) and not re.search(r"incorrect|wrong", str(cls), re.I):
        return True
    m = re.findall(r"\d+", bg or "")
    if len(m) >= 3:
        r, g, b = int(m[0]), int(m[1]), int(m[2])
        return g > r + 30 and g > b + 30
    return False


def find_green(btns):
    for b in btns:
        try:
            if is_green(b):
                return b
        except StaleElementReferenceException:
            continue
    return None


DK_JS = """
const want = ["don't know", "don\u2019t know", "dont know", "weet niet", "ik weet het niet", "can't speak now", "can\u2019t speak now"];
const els = [...document.querySelectorAll('button,a,div,span')].filter(e => {
  const t = (e.innerText || '').trim().toLowerCase();
  return want.includes(t) && e.offsetParent !== null && e.children.length <= 2;
});
return els.length ? els[els.length - 1] : null;
"""


def dont_know_btn():
    for css in ("#quiz-do-not-know-btn a", "#quiz-do-not-know-btn button", "#quiz-do-not-know-btn"):
        el = first(css)
        if el is not None:
            return el
    try:
        return driver.execute_script(DK_JS)
    except Exception:
        return None


INFO_JS = """
const s = arguments[0];
const a = s.querySelector('.quiz-clip-preview-active-word');
const any = a || s.querySelector('[data-studied-phrase]') || document.querySelector('.captions-view [data-studied-phrase]');
if (!any) return null;
const g = (e, k) => (e && e.getAttribute(k)) || '';
return {
  word: g(a, 'data-word'), ispeech: g(a, 'data-tkn-ispeech-id'), definition: g(a, 'data-definition'),
  native: g(any, 'data-native-phrase'), studied: g(any, 'data-studied-phrase'),
};
"""


def dom_info(slide):
    """woord/zin die fluentu zelf in de vraag-html heeft staan (actieve woord + vertaling)."""
    try:
        return driver.execute_script(INFO_JS, slide) or {}
    except Exception:
        return {}


def remember_sentence(info):
    """franse zin + engelse vertaling uit de vraag-html onthouden. later nodig voor de bankknoppen-oefening (CQ6)."""
    fr, en = info.get("studied", ""), info.get("native", "")
    if sent_key(fr) and sent_key(en) and kb["en2fr"].get(sent_key(en)) != tidy(fr):
        kb["fr2en"][sent_key(fr)] = en
        kb["en2fr"][sent_key(en)] = tidy(fr)
        save_kb()


def wait_user_answer(timeout=180):
    end = time.time() + timeout
    while time.time() < end:
        check()
        if first(SEL["next"]):
            return True
        time.sleep(0.3)
    return False


def do_mc(slide):
    btns = vis(SEL["mc"])
    labels = [mc_label(b) for b in btns]
    opts = [nrm(t) for t in labels]
    raw = set(labels)
    skip = {"don't know", "dont know", "already know", "continue"}
    cue_lines = []
    for l in lines_of(slide)[1:]:
        if l in raw or re.fullmatch(r"\d", l) or l.lower() in skip:
            continue
        if any(l.endswith(t) and l[: -len(t)].strip().isdigit() for t in raw):
            continue
        cue_lines.append(l)
    key = nrm(" | ".join(cue_lines))
    hint = ""
    for l in cue_lines:
        if l.lower().startswith("hint:"):
            hint = l[5:].strip()
    log("keuze: " + key[:80])

    choice = None
    info = dom_info(slide)
    remember_sentence(info)
    if info.get("ispeech"):
        for i, b in enumerate(btns):
            if b.get_attribute("data-tkn-ispeech-id") == info["ispeech"]:
                choice = i
                break
    if choice is None and info.get("word") and nrm(info["word"]) in opts:
        choice = opts.index(nrm(info["word"]))
    if choice is None and info.get("native"):
        nk = sent_key(info["native"])
        for i, l in enumerate(labels):
            if sent_key(l) == nk:
                choice = i
                break
    if choice is None and key in kb["mem"] and nrm(kb["mem"][key]) in opts:
        choice = opts.index(nrm(kb["mem"][key]))
    if choice is None and hint:
        for w in find_defs(hint):
            if nrm(w) in opts:
                choice = opts.index(nrm(w))
                break
    if choice is None:
        body = [l for l in cue_lines if not l.lower().startswith("hint:")]
        cands = [" ".join(body)] + [" ".join(body[i:]) for i in range(1, min(len(body), 3))] + body
        for c in cands:
            if not sent_key(c):
                continue
            tr = kb["fr2en"].get(sent_key(c))
            if tr and nrm(tr) in opts:
                choice = opts.index(nrm(tr))
                break

    if choice is None:
        if ASK_UNKNOWN and ask_mc is not None:
            idx = ask_mc(key[:120], labels)
            if idx is None:
                raise Stopped()
            if idx >= 0:
                choice = idx
            else:
                wait_user_answer()
                g = find_green(vis(SEL["mc"]))
                if g is not None:
                    kb["mem"][key] = mc_label(g)
                    save_kb()
                return
        else:
            n = reveal_fail.get(key, 0)
            dk = dont_know_btn()
            if dk is None or n >= 3:
                dump_debug("mc-geen-reveal")
                raise RuntimeError("kan vraag niet beantwoorden of laten zien: " + key[:70])
            log("  onbekend -> 'weet niet', antwoord leren")
            click(dk)
            pause(0.8)
            g = find_green(vis(SEL["mc"]))
            if g is None:
                reveal_fail[key] = n + 1
                dump_debug("mc-reveal-niet-groen")
            else:
                kb["mem"][key] = mc_label(g)
                log("  geleerd: " + kb["mem"][key])
                save_kb()
                bump("geleerd")
            return

    click(btns[choice])
    log("  -> " + labels[choice])
    bump("mc")
    pause(0.7)
    g = find_green(vis(SEL["mc"]))
    if g is not None:
        kb["mem"][key] = mc_label(g)
        save_kb()


# ---------- klik in volgorde ----------
def order_button_pos(btn, toks, ptr):
    """waar staat het woord van deze knop in de franse zin (vanaf ptr)? (positie, lengte) of (None, 0)."""
    wt = cq6_tokens(btn.get_attribute("data-word") or btn.get_attribute("textContent") or "")
    if not toks or not wt:
        return None, 0
    for i in range(ptr, len(toks) - len(wt) + 1):
        if toks[i:i + len(wt)] == wt:
            return i, len(wt)
    return None, 0


def do_order():
    # data-place = positie in de hele zin (inclusief al ingevulde woorden en leestekens),
    # dus de knoppen hebben bv. 2, 4, 7, 6. oplopend klikken.
    # afleiders kunnen DEZELFDE data-place hebben als het juiste woord (la/le): dan beslist de franse zin.
    slide = get_slide()
    info = dom_info(slide) if slide is not None else {}
    remember_sentence(info)
    target = info.get("studied") or ""
    if not target:
        en = cq6_info().get("en", "")
        target = kb["en2fr"].get(sent_key(en), "") if en else ""
    toks = cq6_tokens(target) if target else []
    places = set()
    for b in vis(SEL["order"]):
        p = (b.get_attribute("data-place") or "").strip()
        if p.lstrip("-").isdigit():
            places.add(int(p))
    places = sorted(places)
    log("volgorde: " + str(len(places)) + " plekken" + ("" if toks else " (zin onbekend)"))
    if not places:
        dump_debug("order-geen-places")
        raise RuntimeError("volgorde: geen data-place gevonden")
    ptr = 0
    for place in places:
        cands = []
        for _ in range(6):
            cands = [b for b in vis(SEL["order"]) if b.get_attribute("data-place") == str(place)]
            if cands:
                break
            pause(0.3)
        if not cands:
            dump_debug("order-mist-knop")
            raise RuntimeError("volgorde knop " + str(place) + " niet gevonden")
        btn = cands[0]
        best = None
        for b in cands:
            pos, n = order_button_pos(b, toks, ptr)
            if pos is not None and (best is None or pos < best[0]):
                best = (pos, b, n)
        if best is not None:
            btn = best[1]
            ptr = best[0] + best[2]
            if len(cands) > 1:
                log("  plek " + str(place) + ": " + (btn.get_attribute("data-word") or "?") + " (afleider overgeslagen)")
        elif len(cands) > 1:
            log("  plek " + str(place) + ": twee knoppen, zin onbekend, eerste genomen")
        click(btn)
        pause(random.uniform(0.3, 0.9))
    pause(0.3)
    click_check()
    tip = wait_result()
    if tip:
        log("  fluentu: " + tip)
    bump("volgorde")
    ensure_continue()


# ---------- typen (best effort) ----------
TIP_JS = """
const e = document.querySelector('.js-answer-tip');
if (!e || e.offsetParent === null) return '';
const cs = getComputedStyle(e);
if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return '';
return (e.innerText || '').trim().toLowerCase();
"""


def answer_tip():
    try:
        return driver.execute_script(TIP_JS) or ""
    except Exception:
        return ""


def letters_only(s):
    return re.sub(r"[\W_]+", "", s or "")


def click_check():
    box = first("#quiz-answer-btn")
    if box is not None and "disabled" in (box.get_attribute("class") or ""):
        return False
    for b in vis(SEL["check"]):
        if "disabled" in (b.get_attribute("class") or ""):
            continue
        click(b)
        return True
    return False


def wait_result(seconds=3.5):
    """wacht tot fluentu 'Correct!' toont of de Continue knop verschijnt."""
    end = time.time() + seconds
    while time.time() < end:
        pause(0.25)
        nudge()
        tip = answer_tip()
        if tip or first(SEL["next"]):
            return tip
    return ""


BIG_SEL = "#translator-input, .js-quiz-answer-input-field, textarea, input[type='text']:not([disabled]), [contenteditable='true']"


def find_big_input(slide=None):
    el = first(BIG_SEL, slide) if slide is not None else None
    return el or first(".quiz-container " + BIG_SEL.replace(", ", ", .quiz-container "))


unknown_n = 0


def do_unknown(head):
    """scherm dat we niet herkennen. NOOIT 'weet niet' klikken: dat telt als fout en geeft herhaal-lessen."""
    global unknown_n
    unknown_n += 1
    if unknown_n < 4:
        pause(1.0)  # misschien nog aan het laden (vakjes verschijnen soms later)
        return
    if unknown_n == 4:
        log("onbekend scherm '" + head[:40] + "': ik raak niets aan. stuur de debugmap")
        dump_debug("onbekend")
    if ASK_UNKNOWN and ask_open is not None:
        res = ask_open("onbekend scherm: " + head[:60] + "\n(doe het zelf, klik daarna op OK of 'Zelf doen')")
        if res is None:
            raise Stopped()
        wait_user_answer()
    else:
        pause(1.0)


CONT_JS = """
const b = document.querySelector('#quiz-next-round button');
if (!b) return 'none';
const box = document.querySelector('#quiz-next-round');
if (getComputedStyle(box).display === 'none') return 'hidden';
b.click();
return 'clicked';
"""


def ensure_continue(timeout=6.0):
    """na een antwoord: wacht tot 'Continue' er is en klik (anders js-klik, anders Enter). nooit blijven hangen."""
    from selenium.webdriver.common.action_chains import ActionChains
    sig0 = signature()
    end = time.time() + timeout
    entered = False
    while time.time() < end:
        check()
        nudge()
        nxt = first(SEL["next"])
        if nxt is not None:
            click(nxt)
            log("doorgaan")
            return True
        try:
            r = driver.execute_script(CONT_JS)
        except Exception:
            r = None
        if r == "clicked":
            log("doorgaan (js)")
            return True
        if not entered and time.time() > end - timeout / 2:
            nudge(True)
        if not entered and time.time() > end - timeout / 2 and signature() == sig0:
            ActionChains(driver).send_keys(Keys.ENTER).perform()
            entered = True
        pause(0.3)
    log("  geen Continue gevonden na antwoord")
    dump_debug("continue-mist")
    return False


CQ6_JS = """
const q = (s) => document.querySelector(s);
const en = ((q('.rectangle-text p') || {}).textContent || '').trim();
const slots = [...document.querySelectorAll('#words-container li')].map(li => ({text: (li.textContent || '').trim(), pre: li.classList.contains('prefilled')}));
const bank = [...document.querySelectorAll('#buttons-container button')].map(b => (b.textContent || '').trim());
const ans = [...document.querySelectorAll('#correct-words-container li')].map(li => (li.textContent || '').trim());
return {en: en, slots: slots, bank: bank, ans: ans};
"""


def cq6_info():
    try:
        return driver.execute_script(CQ6_JS) or {}
    except Exception:
        return {}


cq6_tried = set()


def type_on_page(text):
    from selenium.webdriver.common.action_chains import ActionChains
    ActionChains(driver).send_keys(text).perform()


def cq6_tokens(s):
    return re.findall(r"\w+'?", nrm(s))


# Elke lege slot heeft min-width = breedte van het juiste woord (14px Source Sans, afgerond).
# Na elke klik komt er een nieuwe bank van 4 woorden voor het volgende slot: kies het woord waarvan de breedte past.
CQ6_SLOT_JS = """
const li = document.querySelector('#words-container li.active');
const empties = document.querySelectorAll('#words-container li.empty').length;
const w = li ? parseFloat(li.style.minWidth) : NaN;
return {w: isNaN(w) ? null : w, empties: empties, idx: li ? li.getAttribute('data-index') : null};
"""

CQ6_MEASURE_JS = """
const labels = arguments[0];
const root = document.querySelector('#words-container') || document.body;
const fam = getComputedStyle(root).fontFamily || 'sans-serif';
const c = document.createElement('canvas').getContext('2d');
c.font = '400 14px ' + fam;
const m = (s) => c.measureText(s).width;
return labels.map(l => l.indexOf('...') >= 0
  ? [m(l.split('...')[0].trim())]
  : [m(l)]);
"""


def cq6_candidates(slot_w, widths, tol=1.0):
    """indexen van knoppen waarvan de breedte bij het slot past (slot = afgeronde breedte), beste eerst."""
    if slot_w is None:
        return []
    diffs = [min(abs(slot_w - c) for c in cands) if cands else 999.0 for cands in widths]
    return [i for i in sorted(range(len(diffs)), key=lambda i: diffs[i]) if diffs[i] <= tol]


def cq6_def_score(label, en_norm):
    """hoeveel van de bekende engelse betekenissen van dit woord staan in de engelse zin?"""
    names = {nrm(label), nrm(label.split("...")[0])}
    score = 0
    for k in kb["defs"]:
        parts = k.split("|", 2)
        if len(parts) < 3 or parts[2] not in names:
            continue
        for d in parts[1].split(";"):
            d = d.strip()
            if len(d) >= 2 and re.search(r"(?<!\w)" + re.escape(d) + r"(?!\w)", en_norm):
                score += 1
    return score


def cq6_kb_pick(labels, toks, ptr):
    """fallback: knop waarvan de woorden direct op de volgende plek in de franse zin staan."""
    best, best_len = None, 0
    for i, lab in enumerate(labels):
        if "..." in lab:
            continue
        lt = cq6_tokens(lab)
        if lt and toks[ptr:ptr + len(lt)] == lt and len(lt) > best_len:
            best, best_len = i, len(lt)
    return best, best_len


def cq6_state():
    try:
        return driver.execute_script(CQ6_SLOT_JS) or {}
    except Exception:
        return {}


def cq6_solve(target=None, english=""):
    """vul alle lege slots door steeds het juiste woord uit de bank te klikken. True als alle slots vol zijn."""
    toks = cq6_tokens(target) if target else []
    en_norm = nrm(english)
    ptr = 0
    chosen = []
    stuck = 0
    for _ in range(80):
        check()
        nudge()
        st = cq6_state()
        if st.get("empties") == 0:
            break
        bank = vis("#buttons-container button")
        if not bank:
            pause(0.4)
            stuck += 1
            if stuck > 12:
                break
            continue
        labels = [(b.get_attribute("textContent") or "").strip() for b in bank]
        try:
            widths = driver.execute_script(CQ6_MEASURE_JS, labels)
        except Exception:
            widths = None
        idx, why = None, ""
        cands = cq6_candidates(st.get("w"), widths) if widths else []
        if len(cands) == 1:
            idx, why = cands[0], "breedte"
        elif len(cands) > 1:
            pool = cands
            k, n = cq6_kb_pick([labels[i] for i in pool], toks, ptr) if toks else (None, 0)
            if k is not None:
                idx, why = pool[k], "breedte+zin"
                ptr += n
            else:
                sc = [cq6_def_score(labels[i], en_norm) for i in pool]
                top = max(sc)
                if top > 0 and sc.count(top) == 1:
                    idx, why = pool[sc.index(top)], "breedte+betekenis"
        elif toks:
            k, n = cq6_kb_pick(labels, toks, ptr)
            if k is not None:
                idx, why = k, "zin"
                ptr += n
        if idx is None and chosen and cands:
            idx, why = cands[0], "gok"  # halverwege kun je niet meer terug
        if why == "breedte" and toks:
            lt = cq6_tokens(labels[idx])
            if "..." not in labels[idx] and toks[ptr:ptr + len(lt)] == lt:
                ptr += len(lt)
        if idx is None:
            log("  niet zeker welk woord (breedte " + str(st.get("w")) + "): " + ", ".join(labels))
            return False
        log("  " + str(len(chosen) + 1) + ". " + labels[idx] + "  (" + why + ")")
        click(bank[idx])
        chosen.append(labels[idx])
        bump("cq6-woord")
        # wacht tot het volgende slot actief is of de bank vernieuwd is
        end = time.time() + 3.0
        while time.time() < end:
            pause(0.2)
            st2 = cq6_state()
            if st2.get("idx") != st.get("idx") or st2.get("empties") != st.get("empties"):
                break
        pause(random.uniform(0.15, 0.4))
    return bool(chosen) and cq6_state().get("empties") == 0


def cq6_submit():
    dump_debug("cq6-poging")
    pause(0.3)
    if not click_check():
        type_on_page(Keys.ENTER)
    tip = wait_result()
    if tip:
        log("  fluentu: " + tip)
    return ("correct" in tip) and ("incorrect" not in tip)


def do_cq6():
    """'Translate' met woordenbank (CQ6): per slot een bank van 4 woorden, kies het juiste (breedte-methode)."""
    info = cq6_info()
    en = info.get("en", "")
    log("vertaal-oefening (bank per slot): " + en[:60])
    dump_debug("cq6")
    key = sent_key(en)
    target = kb["en2fr"].get(key)
    done = cq6_solve(target, en)
    if done:
        cq6_submit()
        bump("cq6-ok")
        ensure_continue()
        return
    log("  oplossen lukte niet")
    if ASK_UNKNOWN and ask_open is not None and first(SEL["next"]) is None:
        res = ask_open("dit oefentype kan ik niet oplossen:\n" + en[:80] + "\n(doe het zelf, klik daarna op OK)")
        if res is None:
            raise Stopped()
        wait_user_answer()
        return
    if first(SEL["next"]) is None:
        dk = dont_know_btn()
        if dk is not None:
            log("  -> 'weet niet', antwoord lezen")
            click(dk)
        else:
            log("  geen 'weet niet' meer -> indienen, fout antwoord toont het juiste")
            if not click_check():
                type_on_page(Keys.ENTER)
        pause(0.8)
    ans = [w for w in cq6_info().get("ans", []) if w]
    if ans and en:
        fr = tidy(" ".join(ans))
        kb["en2fr"][key] = fr
        kb["fr2en"][sent_key(fr)] = en
        save_kb()
        log("  antwoord was: " + fr)
    dump_debug("cq6-reveal")
    bump("cq6")
    ensure_continue()


def do_speak():
    dk = dont_know_btn()
    if dk is None:
        pause(0.5)
        return
    log("spreken -> 'kan nu niet praten'")
    click(dk)
    bump("spreken")
    pause(0.8)


def do_typed(slide):
    ls = lines_of(slide)
    hint = ""
    for l in ls:
        if l.lower().startswith("hint:"):
            hint = l[5:].strip()
    log("typen: " + " | ".join(ls[:4])[:90])
    dump_debug("typen")
    info = dom_info(slide)
    remember_sentence(info)

    ids = [b.get_attribute("id") for b in vis(SEL["letters"])]
    big = None if ids else find_big_input(slide)

    cands = []
    full_sentence = big is not None and not heading(slide).startswith("fill in the blank")
    if full_sentence and info.get("studied"):
        cands.append(info["studied"])
    if info.get("word"):
        cands.append(info["word"].replace("...", " "))
    for w in find_defs(hint):
        cands.append(w.replace("...", " "))
    for l in ls:
        fr = kb["en2fr"].get(sent_key(l)) if sent_key(l) else None
        if fr:
            cands.append(fr)

    ans = None
    if ids:
        # letter-vakjes: fluentu zet apostrofs en spaties zelf neer, dus alleen letters typen.
        for c in cands:
            if len(letters_only(c)) == len(ids):
                ans = letters_only(c)
                break
    elif big is not None and cands:
        ans = tidy(cands[0])  # groot tekstvak: alles zelf typen

    if ans is None and ASK_UNKNOWN and ask_open is not None:
        res = ask_open(" | ".join(ls[:3])[:120])
        if res is None:
            raise Stopped()
        if res == "":
            wait_user_answer()
            return
        ans = letters_only(res) if ids else res

    if ans is None:
        dk = dont_know_btn()
        if dk is None:
            dump_debug("typen-geen-knop")
            raise RuntimeError("typvraag: geen antwoord en geen 'weet niet' knop")
        log("  onbekend -> 'weet niet'")
        click(dk)
        pause(0.8)
        dump_debug("typen-reveal")
        return

    log("  -> " + ans + ("  (" + str(len(ids)) + " vakjes)" if ids else "  (groot vak)"))
    if ids:
        for cid, ch in zip(ids, ans):
            inp = driver.find_element(By.CSS_SELECTOR, "#" + cid)
            inp.send_keys(ch)
            pause(random.uniform(0.04, 0.14))
        last = driver.find_element(By.CSS_SELECTOR, "#" + ids[-1])
    else:
        click(big)
        try:
            big.clear()
        except Exception:
            pass
        big.send_keys(ans)
        last = big
    pause(0.3)
    if not click_check():
        last.send_keys(Keys.ENTER)
    bump("getypt")
    tip = wait_result()
    if tip:
        log("  fluentu: " + tip)
    ensure_continue()


# ---------- leerscherm ----------
def learn(slide):
    ls = [l for l in lines_of(slide) if l.lower() not in ("continue", "already know")]
    log("leren: " + " | ".join(ls)[:100])
    dump_debug("leren")
    if len(ls) >= 3 and ls[2].startswith("("):
        kb["defs"][dkey(ls[2], ls[1])] = ls[1]
        bump("woorden")
    info = dom_info(slide)
    if info.get("studied") and info.get("native"):
        if sent_key(info["studied"]) and sent_key(info["native"]):
            kb["fr2en"][sent_key(info["studied"])] = info["native"]
            kb["en2fr"][sent_key(info["native"])] = tidy(info["studied"])
    save_kb()


# ---------- videopagina scannen ----------
SCAN_JS = """
const TAGS = ['data-part-of-speech', 'data-style', 'data-gender', 'data-quantity', 'data-tense', 'data-formality', 'data-form', 'data-casus', 'data-persons'];
const out = {words: [], vocab: [], sentences: []};
document.querySelectorAll('#dialogue .phrase-words').forEach(pw => {
  const wrap = pw.parentElement;
  const tr = wrap ? wrap.querySelector('.phrase-translation') : null;
  const any = pw.querySelector('[data-studied-phrase]');
  if (any) {
    const fr = any.getAttribute('data-studied-phrase') || '';
    const en = (tr && tr.textContent.trim()) || any.getAttribute('data-native-phrase') || '';
    if (fr && en) out.sentences.push({fr: fr, en: en});
  }
  pw.querySelectorAll('[data-word][data-definition]').forEach(el => {
    if (el.className && /ignored/.test(String(el.className))) return;
    const word = el.getAttribute('data-word') || '';
    const def = el.getAttribute('data-definition') || '';
    if (!word || !def) return;
    const tags = TAGS.map(a => (el.getAttribute(a) || '').trim()).filter(x => x);
    out.words.push({word: word, definition: def, tags: tags});
  });
});
document.querySelectorAll('#vocab-list tr[data-word]').forEach(tr => {
  const word = tr.getAttribute('data-word') || '';
  const def = tr.getAttribute('data-definition') || '';
  if (word && def) out.vocab.push({word: word, definition: def});
});
return out;
"""


def scan_video_page():
    """leest woordenlijst + dialoog van de videopagina in de kennisbank."""
    dump_debug("video")
    try:
        data = driver.execute_script(SCAN_JS) or {}
    except Exception as e:
        file_log("video scan fout: " + type(e).__name__)
        return
    nw = nv = ns = 0
    for w in data.get("words", []):
        kb["defs"][dkey(" ".join(w.get("tags", [])) + " " + w["definition"], w["word"])] = w["word"]
        nw += 1
    for v in data.get("vocab", []):
        kb["defs"][dkey(v["definition"], v["word"])] = v["word"]
        nv += 1
    for s in data.get("sentences", []):
        kb["fr2en"][sent_key(s["fr"])] = s["en"]
        kb["en2fr"][sent_key(s["en"])] = tidy(s["fr"])
        ns += 1
    save_kb()
    log("videopagina: " + str(nv) + " vocab, " + str(nw) + " woorden, " + str(ns) + " zinnen gelezen")
    if nw + nv + ns == 0:
        log("niks gevonden op de pagina, html staat in de debugmap (video-1)")
    bump("zinnen")


# ---------- hoofdlus ----------
def goto_quiz():
    if "/learning/" in driver.current_url:
        return
    link = first(SEL["quiz_link"])
    if link is not None:
        log("quiz openen...")
        click(link)
        pause(3)


def try_restart():
    for el in vis(SEL["restart"]):
        try:
            t = (el.text or "").strip()
            if t and len(t) < 40 and RESTART_RE.search(t) and "know" not in t.lower():
                log("opnieuw oefenen: " + t)
                click(el)
                pause(2)
                return True
        except StaleElementReferenceException:
            continue
    return False


RESULTS_CSS = ".game-results, .daily-goal-content"


def ref_video_url():
    try:
        r = driver.execute_script("return document.referrer || ''") or ""
    except Exception:
        r = ""
    return r if "/video/" in r else None


def wait_results_done(timeout=25):
    """eindscherm ('Brilliant! +228'): even wachten tot de animatie klaar is en de voortgang is opgeslagen."""
    pts = ""
    try:
        el = first(".js-points-val")
        pts = (el.text or "").strip() if el is not None else ""
    except Exception:
        pass
    log("ronde klaar" + (", +" + pts + " punten" if pts else "") + ". even wachten...")
    end = time.time() + timeout
    while time.time() < end:
        check()
        nudge()
        if first(SEL["next"]):
            break
        pause(0.5)
    pause(random.uniform(2.0, 3.5))


def open_url(url):
    from selenium.common.exceptions import UnexpectedAlertPresentException
    for _ in range(2):
        try:
            driver.get(url)
            return
        except UnexpectedAlertPresentException:
            try:
                driver.switch_to.alert.accept()
            except Exception:
                pass


def step():
    if first(RESULTS_CSS):
        return "results"
    nxt = first(SEL["next"])
    slide = get_slide()
    if nxt is not None:
        if heading(slide).startswith("learn"):
            learn(slide)
            pause(KNOW_DELAY)
        click(nxt)
        log("doorgaan")
        return "ok"
    if slide is None:
        return "noslide"
    head = heading(slide)
    if head.startswith("loading") or "loading words" in inner_text(slide).lower():
        pause(0.7)
        return "ok"
    if first(SEL["order"]):
        do_order()
    elif first(SEL["mc"]):
        do_mc(slide)
    elif head.startswith("listen and repeat") or first(".quiz-speaking-mic-button"):
        do_speak()
    elif first("#words-container") and first("#buttons-container"):
        do_cq6()
    elif first(SEL["letters"]) or find_big_input(slide) is not None:
        do_typed(slide)
    else:
        do_unknown(head)
        return "ok"
    global unknown_n
    unknown_n = 0
    return "ok"


def signature():
    s = get_slide()
    return driver.current_url + "|" + (inner_text(s) if s is not None else "")


def finish(msg):
    save_kb()
    if stats:
        log("totaal: " + ", ".join(k + " " + str(v) for k, v in stats.items()))
    return msg


def run(opts=None):
    opts = opts or {}
    rounds = int(opts.get("rounds", 0))  # 0 = blijven herhalen
    if not alive():
        raise RuntimeError("browser is niet open")
    load_kb()
    dump_count.clear()
    reveal_fail.clear()
    stats.clear()
    global unknown_n
    unknown_n = 0
    cq6_tried.clear()
    round_no = 1
    last, same, restarts = None, 0, 0
    empty_rounds = 0
    try:
        video_url = driver.current_url if "/video/" in driver.current_url else ref_video_url()
        if "/video/" in driver.current_url:
            scan_video_page()
        goto_quiz()
        if video_url is None:
            video_url = ref_video_url()
        mark = sum(stats.values())
        log("ronde 1")
        focus_emulation()
        while True:
            check()
            nudge()
            sig = signature()
            same = same + 1 if sig == last else 0
            last = sig
            result = "ok"
            if same < STUCK_LIMIT:
                try:
                    result = step()
                except (StaleElementReferenceException, NoSuchElementException):
                    pause(0.3)
                    continue
            if result == "results":
                wait_results_done()
                empty_rounds = empty_rounds + 1 if sum(stats.values()) == mark else 0
                if rounds and round_no >= rounds:
                    log("rondes klaar")
                    return finish("done")
                if empty_rounds >= 2:
                    log("twee rondes zonder iets te doen: klaar?")
                    return finish("done")
                if not video_url:
                    log("geen video-link bekend (begin op de videopagina). gestopt.")
                    return finish("done")
                log("terug naar de video: " + video_url)
                open_url(video_url)
                pause(3)
                scan_video_page()
                goto_quiz()
                round_no += 1
                mark = sum(stats.values())
                same, last = 0, None
                log("ronde " + str(round_no))
                continue
            if result == "noslide" or same >= STUCK_LIMIT:
                if rounds and round_no >= rounds:
                    log("rondes klaar")
                    return finish("done")
                if restarts < MAX_RESTARTS and try_restart():
                    restarts += 1
                    round_no += 1
                    same, last = 0, None
                    log("ronde " + str(round_no))
                    continue
                dump_debug("vast")
                log("scherm verandert niet meer. kijk in de debugmap")
                return finish("vast")
            word_delay()
    except Stopped:
        log("gestopt")
        return finish("stopped")
    except RuntimeError as e:
        log("gestopt: " + str(e))
        return finish("fout")
