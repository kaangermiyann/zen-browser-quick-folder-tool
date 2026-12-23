"""End-to-end test: starts a separate headless Zen with a temporary profile. Usage: python3 test/e2e.py"""
import atexit, http.server, json, os, pathlib, shutil, socket, subprocess, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
ZEN = "/Applications/Zen.app/Contents/MacOS/zen"
PORT = 28291
META = "\ue03d"


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"<title>Page {self.path}</title><a id=a href='http://localhost:{self.server.server_port}/other'>other site</a>".encode()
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
        atexit.register(self.proc.kill)  # never leave the test browser running, even on errors
        for _ in range(120):
            try:
                self.s = socket.create_connection(("127.0.0.1", PORT), 1)
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("Zen did not start")
        self.s.settimeout(60)
        self.n = 0
        self.recv()
        self.cmd("WebDriver:NewSession", {})
        self.cmd("Marionette:SetContext", {"value": "chrome"})

    def recv(self):
        size = b""
        while (c := self.s.recv(1)) != b":":
            if not c:
                raise ConnectionError("Zen closed the connection")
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
          const until = async f => { for (let i = 0; i < 100; i++) { if (f()) return; await sleep(100); } throw new Error("timed out: " + f); };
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
        """Triggers the extension's real <key> element and returns the notification text."""
        return self.js("""
          win.document.getElementById("klasore-ekle-toast")?.remove();
          const key = [...win.document.querySelectorAll("keyset[id^='ext-keyset-id'] key")].find(k => k.closest("keyset").id.includes("klasore-ekle"));
          if (!key) throw new Error("shortcut is not registered");
          key.doCommand();
          await until(() => win.document.getElementById("klasore-ekle-toast"));
          await sleep(500);
          return win.document.getElementById("klasore-ekle-toast").textContent;""")

    def content(self, url):
        """Switches to the content of the tab showing this URL."""
        self.cmd("Marionette:SetContext", {"value": "content"})
        for h in self.cmd("WebDriver:GetWindowHandles", {}):
            self.cmd("WebDriver:SwitchToWindow", {"handle": h, "focus": False})
            if self.cmd("WebDriver:GetCurrentURL", {})["value"] == url:
                return
        raise RuntimeError("tab not found: " + url)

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
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"  -> {detail}"), flush=True)


STATE = """return {
  cart: own("Cart").map(saved), watches: own("Watches").map(saved),
  watchesNow: own("Watches").map(t => t.linkedBrowser.currentURI.spec),
  selected: saved(gBrowser.selectedTab) || gBrowser.selectedTab.linkedBrowser.currentURI.spec,
  selFolder: gBrowser.selectedTab.closest("zen-folder")?.label ?? null,
  collapsed: folder("Shopping").collapsed };"""


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    A = f"http://127.0.0.1:{srv.server_port}"   # site saved in Watches
    B = f"http://localhost:{srv.server_port}"   # site not saved in any folder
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
        z.cmd("Addon:Install", {"path": str(ROOT / "quick-folder.xpi"), "temporary": False})
        z.js("""await until(() => win.document.querySelector("keyset[id*='klasore-ekle'] key"));""")
        info = z.js("""const {AddonManager} = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
          const a = await AddonManager.getAddonByID("klasore-ekle@local");
          const k = win.document.querySelector("keyset[id*='klasore-ekle'] key");
          return {active: a.isActive, temp: a.temporarilyInstalled, key: k.getAttribute("key"), mod: k.getAttribute("modifiers")};""")
        check("permanent install is active", info["active"] and not info["temp"], info)
        print("      shortcut:", info["mod"], info["key"])

        # Shopping > Cart, Watches (saved: A/)
        z.js("""const t = await open(args[0]);
          const root = gZenFolders.createFolder([], {label: "Shopping"});
          const sub = (label, tabs) => gZenFolders.createFolder(tabs, {label, insertAfter: root.groupContainer.lastElementChild});
          sub("Cart", []); sub("Watches", [t]); await sleep(1500);""", A + "/")
        s = z.js(STATE)
        check("folder layout created", s["watches"] == [A + "/"] and s["cart"] == [], s)

        z.js("gBrowser.selectedTab = own('Watches')[0]; await load(gBrowser.selectedTab, args[0]);", A + "/item1")
        msg = z.shortcut()
        s = z.js(STATE)
        check("no destination set: not added", "No destination" in msg and s["cart"] == [], (msg, s))

        # Choose the destination on the real settings page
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
          s.value = [...s.options].find(x => x.text.trim() === "Cart").value; s.dispatchEvent(new Event("change"));
          return {row: s.parentElement.firstChild.textContent, o, key: document.getElementById("shortcut").textContent};"""})["value"]
        z.cmd("Marionette:SetContext", {"value": "chrome"})
        check("settings page lists folders", ui["row"] == "Shopping" and set(ui["o"]) == {"Not set", "Cart", "Watches"}, ui)
        print("      shortcut on settings page:", ui["key"])
        z.js("await sleep(500); const t = gBrowser.selectedTab; gBrowser.selectedTab = own('Watches')[0]; gBrowser.removeTab(t);")

        msg = z.shortcut()
        z.js("await sleep(1500)")
        s = z.js(STATE)
        check("saved tab: copy goes to Cart", s["cart"] == [A + "/item1"], (msg, s))
        check("saved tab: original tab and link are kept", s["watches"] == [A + "/"] and s["watchesNow"] == [A + "/item1"] and s["selFolder"] == "Watches", s)
        load = z.js("const t = own('Cart')[0]; return [t.linkedBrowser.currentURI.spec, t.pinned, t.hasAttribute('zen-pinned-changed')];")
        check("copy loaded in background and pinned", load == [A + "/item1", True, False], load)

        msg = z.shortcut()
        s = z.js(STATE)
        check("same link: not added twice", "already in" in msg and len(s["cart"]) == 1, (msg, s))

        z.js("gBrowser.selectedTab = await open(args[0]);", A + "/item2")
        msg = z.shortcut()
        z.js("await sleep(1000)")
        s = z.js(STATE)
        n = z.js("return [...win.document.querySelectorAll('.tabbrowser-tab')].filter(t => t.linkedBrowser?.currentURI?.spec === args[0]).length;", A + "/item2")
        check("regular tab (same site): tab itself is moved", sorted(s["cart"]) == [A + "/item1", A + "/item2"] and n == 1 and s["selFolder"] == "Cart", (msg, n, s))

        # Real Cmd+click and key press
        z.js("gBrowser.selectedTab = own('Watches')[0]; await sleep(500);")
        z.content(A + "/item1")
        link = z.cmd("WebDriver:FindElement", {"using": "css selector", "value": "#a"})["value"]
        z.actions([{"type": "key", "id": "k", "actions": [{"type": "keyDown", "value": META}, {"type": "pause"}, {"type": "pause"}, {"type": "pause"}, {"type": "keyUp", "value": META}]},
                   {"type": "pointer", "id": "p", "actions": [{"type": "pause"}, {"type": "pointerMove", "x": 0, "y": 0, "origin": link}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}, {"type": "pause"}]}])
        z.cmd("Marionette:SetContext", {"value": "chrome"})
        z.js("""const find = () => gBrowser.tabs.find(t => t.linkedBrowser.currentURI.spec === args[0]);
          await until(() => find() && !find().hasAttribute("busy")); gBrowser.selectedTab = find(); await sleep(500); gBrowser.selectedBrowser.focus(); await sleep(200);
          win.document.getElementById("klasore-ekle-toast")?.remove();""", B + "/other")
        # As with a real keyboard, the key enters through the browser window, visits the page, then reaches the shortcut.
        z.js("""const tip = Cc["@mozilla.org/text-input-processor;1"].createInstance(Ci.nsITextInputProcessor);
          if (!tip.beginInputTransactionForTests(win)) throw new Error("could not send key");
          const K = win.KeyboardEvent, keys = [["Control", "ControlLeft", K.DOM_VK_CONTROL], ["Shift", "ShiftLeft", K.DOM_VK_SHIFT], ["S", "KeyS", K.DOM_VK_S]]
            .map(([key, code, keyCode]) => new K("", {key, code, keyCode}));
          keys.forEach(k => tip.keydown(k)); keys.reverse().forEach(k => tip.keyup(k));""")
        msg = z.js("""await until(() => win.document.getElementById("klasore-ekle-toast")); await sleep(500);
          return win.document.getElementById("klasore-ekle-toast").textContent;""")
        s = z.js(STATE)
        check("other site opened with Cmd+click + key press: moved", B + "/other" in s["cart"], (msg, s))

        z.js("own('Cart').filter(t => saved(t).startsWith(args[0])).forEach(t => gBrowser.removeTab(t)); await sleep(800); gBrowser.selectedTab = await open(args[0] + '/unsaved');", B)
        msg = z.shortcut()
        s = z.js(STATE)
        check("unsaved site: stays put", "isn't saved" in msg and s["selFolder"] is None, (msg, s))

        z.js("gBrowser.selectedTab = await open('about:license');")
        msg = z.shortcut()
        check("about: page is rejected", "can't be added" in msg, msg)

        z.js("const t = await open(args[0]); gBrowser.selectedTab = t; folder('Shopping').collapsed = true; await sleep(1000);", A + "/item3")
        msg = z.shortcut()
        z.js("await sleep(1000)")
        s = z.js(STATE)
        check("moved into a collapsed folder", A + "/item3" in s["cart"], (msg, s))

        z.js("const t = await open(args[0] + '/'); gZenFolders.createFolder([t], {label: 'Other'}); gBrowser.selectedTab = await open(args[0] + '/item4'); await sleep(800);", A)
        msg = z.shortcut()
        s = z.js(STATE)
        check("site saved in two top-level folders: no guessing", "more than one" in msg and A + "/item4" not in s["cart"], (msg, s))
        z.js("await folder('Other').delete(); await sleep(4000);")

        before = z.js(STATE)
        z.quit()
        z = Zen(profile)
        z.js("await gZenWorkspaces.promiseInitialized; await until(() => folder('Cart')); await sleep(3000);")
        s = z.js(STATE)
        check("restart: folders and links persist", s["cart"] == before["cart"] and s["watches"] == before["watches"], (before, s))
        z.js("""await until(() => win.document.querySelector("keyset[id*='klasore-ekle'] key")); gBrowser.selectedTab = await open(args[0]);""", A + "/item5")
        msg = z.shortcut()
        s = z.js(STATE)
        check("restart: extension and settings work", A + "/item5" in s["cart"], (msg, s))
        finished = True
    finally:
        if z:
            z.quit()
        srv.shutdown()
        if finished and not failed:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print("profile:", tmp)
    print("FAILED:" if failed else "ALL PASSED", failed or "")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
