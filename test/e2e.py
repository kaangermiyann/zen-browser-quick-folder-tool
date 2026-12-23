"""Uçtan uca test: geçici profille ayrı, görünmez bir Zen açar. Kullanım: python3 test/e2e.py"""
import atexit, http.server, json, os, pathlib, shutil, socket, subprocess, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
ZEN = "/Applications/Zen.app/Contents/MacOS/zen"
PORT = 28291
META = "\ue03d"


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"<title>Sayfa {self.path}</title><a id=a href='http://localhost:{self.server.server_port}/dis'>baska site</a>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Zen:
    def __init__(self, profile):
        self.proc = subprocess.Popen(
            [ZEN, "--headless", "--no-remote", "--profile", profile, "--marionette"],
            env={**os.environ, "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"},
            stdout=open(profile + ".log", "a"), stderr=subprocess.STDOUT)
        atexit.register(self.proc.kill)  # hata olsa da test tarayıcısı açık kalmasın
        for _ in range(120):
            try:
                self.s = socket.create_connection(("127.0.0.1", PORT), 1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("Zen açılmadı")
        self.s.settimeout(60)
        self.n = 0
        self.recv()
        self.cmd("WebDriver:NewSession", {})
        self.cmd("Marionette:SetContext", {"value": "chrome"})

    def recv(self):
        size = b""
        while (c := self.s.recv(1)) != b":":
            if not c:
                raise ConnectionError("Zen bağlantısı kapandı")
            size += c
        data = b""
        while len(data) < int(size):
            data += self.s.recv(int(size) - len(data))
        return json.loads(data)

    def cmd(self, name, params):
        self.n += 1
        msg = json.dumps([0, self.n, name, params]).encode()
        self.s.sendall(str(len(msg)).encode() + b":" + msg)
        _, _, err, res = self.recv()
        if err:
            raise RuntimeError(f"{name}: {err['message']}\n{err.get('stacktrace', '')[:600]}")
        return res

    def js(self, body, *args):
        script = """const done = arguments[arguments.length - 1], args = [...arguments].slice(0, -1);
          const win = Services.wm.getMostRecentWindow("navigator:browser"), {gBrowser, gZenFolders, gZenWorkspaces} = win;
          const sleep = ms => new Promise(r => win.setTimeout(r, ms));
          const until = async f => { for (let i = 0; i < 100; i++) { if (f()) return; await sleep(100); } throw new Error("zaman aşımı: " + f); };
          const folder = n => [...win.document.querySelectorAll("zen-folder")].find(f => f.label === n);
          const saved = t => t._zenPinnedInitialState?.entry?.url;
          const own = n => [...folder(n).querySelectorAll(".tabbrowser-tab")].filter(t => t.closest("zen-folder") === folder(n) && !t.hasAttribute("zen-empty-tab"));
          const load = async (t, u) => { t.linkedBrowser.fixupAndLoadURIString(u, {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()}); await until(() => t.linkedBrowser.currentURI.spec === u && !t.hasAttribute("busy")); };
          const open = async (u, o = {}) => { const t = gBrowser.addTab("about:blank", {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), ...o}); await load(t, u); return t; };
          (async () => {""" + body + """})().then(v => done({v}), e => done({e: e + "\\n" + e.stack}));"""
        r = self.cmd("WebDriver:ExecuteAsyncScript", {"script": script, "args": list(args), "sandbox": "system", "newSandbox": False, "scriptTimeout": 60000})["value"]
        if "e" in r:
            raise RuntimeError(r["e"])
        return r.get("v")

    def shortcut(self):
        """Eklentinin gerçek <key> öğesini tetikler, bildirim metnini döndürür."""
        return self.js("""
          win.document.getElementById("klasore-ekle-toast")?.remove();
          const key = [...win.document.querySelectorAll("keyset[id^='ext-keyset-id'] key")].find(k => k.closest("keyset").id.includes("klasore-ekle"));
          if (!key) throw new Error("kısayol kayıtlı değil");
          key.doCommand();
          await until(() => win.document.getElementById("klasore-ekle-toast"));
          await sleep(500);
          return win.document.getElementById("klasore-ekle-toast").textContent;""")

    def content(self, url):
        """Verilen adresteki sekmenin içeriğine geçer."""
        self.cmd("Marionette:SetContext", {"value": "content"})
        for h in self.cmd("WebDriver:GetWindowHandles", {}):
            self.cmd("WebDriver:SwitchToWindow", {"handle": h, "focus": False})
            if self.cmd("WebDriver:GetCurrentURL", {})["value"] == url:
                return
        raise RuntimeError("sekme bulunamadı: " + url)

    def actions(self, actions):
        self.cmd("WebDriver:PerformActions", {"actions": actions})

    def quit(self):
        try:
            self.cmd("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        except (RuntimeError, ConnectionError, OSError):
            pass
        try:
            self.proc.wait(40)
        except subprocess.TimeoutExpired:
            self.proc.kill()


failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("GEÇTİ  " if ok else "KALDI  ") + name + ("" if ok else f"  -> {detail}"), flush=True)


STATE = """return {
  sepet: own("Sepet").map(saved), saat: own("Saat").map(saved),
  saatNow: own("Saat").map(t => t.linkedBrowser.currentURI.spec),
  selected: saved(gBrowser.selectedTab) || gBrowser.selectedTab.linkedBrowser.currentURI.spec,
  selFolder: gBrowser.selectedTab.closest("zen-folder")?.label ?? null,
  collapsed: folder("Alış-Veriş").collapsed };"""


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    A = f"http://127.0.0.1:{srv.server_port}"   # Saat'te kayıtlı site
    B = f"http://localhost:{srv.server_port}"   # hiçbir klasörde olmayan site
    tmp = tempfile.mkdtemp(prefix="zen-e2e-")
    profile = tmp + "/profile"
    pathlib.Path(profile).mkdir()
    prefs = {"marionette.port": PORT, "xpinstall.signatures.required": False, "extensions.experiments.enabled": True, "zen.welcome-screen.seen": True,
             "browser.shell.checkDefaultBrowser": False, "browser.startup.page": 3, "app.update.auto": False,
             "app.update.disabledForTesting": True, "datareporting.policy.dataSubmissionEnabled": False}
    pathlib.Path(profile, "user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items()))
    z = None
    finished = False
    try:
        z = Zen(profile)
        z.js("await gZenWorkspaces.promiseInitialized; await sleep(1000);")
        z.cmd("Addon:Install", {"path": str(ROOT / "klasore-ekle.xpi"), "temporary": False})
        z.js("""await until(() => win.document.querySelector("keyset[id*='klasore-ekle'] key"));""")
        info = z.js("""const {AddonManager} = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
          const a = await AddonManager.getAddonByID("klasore-ekle@local");
          const k = win.document.querySelector("keyset[id*='klasore-ekle'] key");
          return {active: a.isActive, temp: a.temporarilyInstalled, key: k.getAttribute("key"), mod: k.getAttribute("modifiers")};""")
        check("kalıcı kurulum etkin", info["active"] and not info["temp"], info)
        print("       kısayol:", info["mod"], info["key"])

        # Alış-Veriş > Sepet, Saat (kayıtlı: A/)
        z.js("""const t = await open(args[0]);
          const root = gZenFolders.createFolder([], {label: "Alış-Veriş"});
          const sub = (label, tabs) => gZenFolders.createFolder(tabs, {label, insertAfter: root.groupContainer.lastElementChild});
          sub("Sepet", []); sub("Saat", [t]); await sleep(1500);""", A + "/")
        s = z.js(STATE)
        check("klasör düzeni kuruldu", s["saat"] == [A + "/"] and s["sepet"] == [], s)

        z.js("gBrowser.selectedTab = own('Saat')[0]; await load(gBrowser.selectedTab, args[0]);", A + "/urun1")
        msg = z.shortcut()
        s = z.js(STATE)
        check("ayarsız klasör: eklenmez", "seçilmemiş" in msg and s["sepet"] == [], (msg, s))

        # Hedefi gerçek ayar sayfasından seç
        opt = z.js("""const p = WebExtensionPolicy.getByID("klasore-ekle@local");
          const t = gBrowser.addTab(p.getURL("options.html"), {triggeringPrincipal: p.extension.principal});
          gBrowser.selectedTab = t; await until(() => !t.hasAttribute("busy") && t.linkedBrowser.currentURI.spec.endsWith("options.html"));
          await sleep(800); return t.linkedBrowser.browsingContext.id;""")
        z.cmd("Marionette:SetContext", {"value": "content"})
        for h in z.cmd("WebDriver:GetWindowHandles", {}):
            z.cmd("WebDriver:SwitchToWindow", {"handle": h, "focus": False})
            if z.cmd("WebDriver:GetCurrentURL", {})["value"].endswith("options.html"):
                break
        ui = z.cmd("WebDriver:ExecuteScript", {"args": [], "script": """
          const s = document.querySelector("select"), o = [...s.options].map(x => x.text.trim());
          s.value = [...s.options].find(x => x.text.trim() === "Sepet").value; s.dispatchEvent(new Event("change"));
          return {row: s.parentElement.firstChild.textContent, o, key: document.getElementById("shortcut").textContent};"""})["value"]
        z.cmd("Marionette:SetContext", {"value": "chrome"})
        check("ayar sayfası klasörleri listeler", ui["row"] == "Alış-Veriş" and set(ui["o"]) == {"Seçilmedi", "Sepet", "Saat"}, ui)
        print("       ayar sayfasındaki kısayol:", ui["key"])
        z.js("await sleep(500); const t = gBrowser.selectedTab; gBrowser.selectedTab = own('Saat')[0]; gBrowser.removeTab(t);")

        msg = z.shortcut()
        z.js("await sleep(1500)")
        s = z.js(STATE)
        check("kayıtlı sekme: kopya Sepet'e", s["sepet"] == [A + "/urun1"], (msg, s))
        check("kayıtlı sekme: ana sekme ve kaydı duruyor", s["saat"] == [A + "/"] and s["saatNow"] == [A + "/urun1"] and s["selFolder"] == "Saat", s)
        load = z.js("const t = own('Sepet')[0]; return [t.linkedBrowser.currentURI.spec, t.pinned, t.hasAttribute('zen-pinned-changed')];")
        check("kopya arka planda yüklendi, sabit", load == [A + "/urun1", True, False], load)

        msg = z.shortcut()
        s = z.js(STATE)
        check("aynı link: ikinci kez eklenmez", "zaten var" in msg and len(s["sepet"]) == 1, (msg, s))

        z.js("gBrowser.selectedTab = await open(args[0]);", A + "/urun2")
        msg = z.shortcut()
        z.js("await sleep(1000)")
        s = z.js(STATE)
        n = z.js("return [...win.document.querySelectorAll('.tabbrowser-tab')].filter(t => t.linkedBrowser?.currentURI?.spec === args[0]).length;", A + "/urun2")
        check("normal sekme (aynı site): kendisi taşınır", sorted(s["sepet"]) == [A + "/urun1", A + "/urun2"] and n == 1 and s["selFolder"] == "Sepet", (msg, n, s))

        # Gerçek Cmd+tık ve gerçek tuş vuruşu
        z.js("gBrowser.selectedTab = own('Saat')[0]; await sleep(500);")
        z.content(A + "/urun1")
        link = z.cmd("WebDriver:FindElement", {"using": "css selector", "value": "#a"})["value"]
        z.actions([{"type": "key", "id": "k", "actions": [{"type": "keyDown", "value": META}, {"type": "pause"}, {"type": "pause"}, {"type": "pause"}, {"type": "keyUp", "value": META}]},
                   {"type": "pointer", "id": "p", "actions": [{"type": "pause"}, {"type": "pointerMove", "x": 0, "y": 0, "origin": link}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}, {"type": "pause"}]}])
        z.cmd("Marionette:SetContext", {"value": "chrome"})
        z.js("""const find = () => gBrowser.tabs.find(t => t.linkedBrowser.currentURI.spec === args[0]);
          await until(() => find() && !find().hasAttribute("busy")); gBrowser.selectedTab = find(); await sleep(500); gBrowser.selectedBrowser.focus(); await sleep(200);
          win.document.getElementById("klasore-ekle-toast")?.remove();""", B + "/dis")
        # Tuş, gerçek klavyedeki gibi tarayıcı penceresinden girer, sayfaya uğrar, sonra kısayola düşer.
        z.js("""const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
          if (!tip.beginInputTransactionForTests(win)) throw new Error("tuş gönderilemedi");
          const K = win.KeyboardEvent, keys = [["Control", "ControlLeft", K.DOM_VK_CONTROL], ["Shift", "ShiftLeft", K.DOM_VK_SHIFT], ["S", "KeyS", K.DOM_VK_S]]
            .map(([key, code, keyCode]) => new K("", {key, code, keyCode}));
          keys.forEach(k => tip.keydown(k)); keys.reverse().forEach(k => tip.keyup(k));""")
        msg = z.js("""await until(() => win.document.getElementById("klasore-ekle-toast")); await sleep(500);
          return win.document.getElementById("klasore-ekle-toast").textContent;""")
        s = z.js(STATE)
        check("Cmd+tıkla açılan farklı site + gerçek tuş vuruşu: taşınır", B + "/dis" in s["sepet"], (msg, s))

        z.js("own('Sepet').filter(t => saved(t).startsWith(args[0])).forEach(t => gBrowser.removeTab(t)); await sleep(800); gBrowser.selectedTab = await open(args[0] + '/yok');", B)
        msg = z.shortcut()
        s = z.js(STATE)
        check("kayıtsız site: yerinde kalır", "kayıtlı değil" in msg and s["selFolder"] is None, (msg, s))

        z.js("gBrowser.selectedTab = await open('about:license');")
        msg = z.shortcut()
        check("about: sayfası reddedilir", "eklenemez" in msg, msg)

        z.js("const t = await open(args[0]); gBrowser.selectedTab = t; folder('Alış-Veriş').collapsed = true; await sleep(1000);", A + "/urun3")
        msg = z.shortcut()
        z.js("await sleep(1000)")
        s = z.js(STATE)
        check("kapalı klasöre taşınır", A + "/urun3" in s["sepet"], (msg, s))

        z.js("const t = await open(args[0] + '/'); gZenFolders.createFolder([t], {label: 'Başka'}); gBrowser.selectedTab = await open(args[0] + '/urun4'); await sleep(800);", A)
        msg = z.shortcut()
        s = z.js(STATE)
        check("iki ana klasörde kayıtlı site: tahmin edilmez", "birden fazla" in msg and A + "/urun4" not in s["sepet"], (msg, s))
        z.js("await folder('Başka').delete(); await sleep(4000);")

        before = z.js(STATE)
        z.quit()
        z = Zen(profile)
        z.js("await gZenWorkspaces.promiseInitialized; await until(() => folder('Sepet')); await sleep(3000);")
        s = z.js(STATE)
        check("yeniden başlatma: klasörler ve adresler korunur", s["sepet"] == before["sepet"] and s["saat"] == before["saat"], (before, s))
        z.js("""await until(() => win.document.querySelector("keyset[id*='klasore-ekle'] key")); gBrowser.selectedTab = await open(args[0]);""", A + "/urun5")
        msg = z.shortcut()
        s = z.js(STATE)
        check("yeniden başlatma: eklenti ve ayar çalışır", A + "/urun5" in s["sepet"], (msg, s))
        finished = True
    finally:
        if z:
            z.quit()
        srv.shutdown()
        if finished and not failed:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print("profil:", tmp)
    print("BAŞARISIZ:" if failed else "TAMAM", failed or "")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
