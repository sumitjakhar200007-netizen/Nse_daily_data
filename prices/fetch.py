"""Fetch ten yearly zips slowly, one at a time, through the site's own download form. Stops at the first refusal; no retries round a block."""
import html, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, urllib.robotparser, http.cookiejar, zipfile
B = "https://www.histdata.com"; UA = "price-history-fetch/1.0 (one-off personal research download)"
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); op.addheaders = [("User-Agent", UA)]
def get(url, data=None, ref=None):
    r = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None, headers={"Referer": ref} if ref else {})
    with op.open(r, timeout=120) as x: return x.status, x.headers.get("Content-Type", ""), x.read()
def stop(m): print("STOP:", m); sys.exit(1)
try: rb = get(B + "/robots.txt")[2].decode("utf-8", "replace")
except urllib.error.HTTPError as e:
    if e.code != 404: stop("robots.txt answered %d" % e.code)
    rb = ""
print("robots.txt:\n" + rb[:1500]); rp = urllib.robotparser.RobotFileParser(); rp.parse(rb.splitlines())
os.makedirs("out", exist_ok=True)
W = [("wtiusd", y) for y in (2024, 2025, 2023, 2022, 2021)] + [("xagusd", y) for y in (2025, 2024, 2023, 2022, 2021)]
for s, y in W:
    if 1:
        page = "%s/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/%s/%d" % (B, s, y)
        if not rp.can_fetch(UA, page): stop("robots.txt asks robots not to open this page")
        try: st, ct, b = get(page)
        except urllib.error.HTTPError as e: stop("page %s %d answered %d" % (s, y, e.code))
        t = b.decode("utf-8", "replace"); forms = [f for f in re.findall(r"<form\b.*?</form>", t, re.S | re.I) if re.search(r'name=["\']tk["\']', f)]
        if not forms: stop("no download form on the page for %s %d (%d bytes)" % (s, y, len(b)))
        f = forms[0]; act = html.unescape(re.search(r'action=["\']([^"\']+)', f).group(1)); url = urllib.parse.urljoin(B, act); d = {}
        for i in re.findall(r"<input\b[^>]*>", f, re.I):
            n, v = re.search(r'name=["\']([^"\']+)', i), re.search(r'value=["\']([^"\']*)', i)
            if n: d[n.group(1)] = html.unescape(v.group(1)) if v else ""
        if urllib.parse.urlparse(url).hostname != "www.histdata.com": stop("the form points to another site")
        if not rp.can_fetch(UA, url): stop("robots.txt asks robots not to use the download form")
        print(s, y, {k: v for k, v in d.items() if k != "tk"}); time.sleep(8)
        try: st, ct, z = get(url, d, page)
        except urllib.error.HTTPError as e: stop("download %s %d answered %d" % (s, y, e.code))
        if not z: print("  empty file at the source, skipped"); time.sleep(20); continue
        if z[:2] != b"PK": stop("not a zip for %s %d (%s, %d bytes)" % (s, y, ct, len(z)))
        p = "/tmp/%s_%d.zip" % (s, y); open(p, "wb").write(z)
        print("  ", [(i.filename, i.file_size) for i in zipfile.ZipFile(p).infolist()])
        subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes256", "-outform", "DER", "-in", p, "-out", "out/%s_%d.zip.enc" % (s, y), "prices/public.pem"], check=True)
        time.sleep(20)
print("done")
