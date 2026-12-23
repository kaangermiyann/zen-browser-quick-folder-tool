/* globals ExtensionAPI, ExtensionCommon, Services */
"use strict";

// Zen'in iç klasör koduna dokunan tek dosya. Zen güncellemesinden sonra bir şey
// bozulursa bakılacak yer burasıdır.

const FOLDER = "zen-folder";
const TOAST_MS = 3000;

const browserWindow = () => Services.wm.getMostRecentWindow("navigator:browser");
const parentFolder = folder => folder.parentElement?.closest(FOLDER) ?? null;

function rootOf(folder) {
  let root = folder;
  for (let up = parentFolder(root); up; up = parentFolder(root)) {
    root = up;
  }
  return root;
}

// Yalnız klasörün kendi sekmeleri; alt klasörlerinkiler ve Zen'in boş yer tutucusu hariç.
const ownTabs = folder =>
  [...folder.querySelectorAll(".tabbrowser-tab")].filter(
    tab => tab.closest(FOLDER) === folder && !tab.hasAttribute("zen-empty-tab")
  );

const currentUrl = tab => tab.linkedBrowser?.currentURI?.spec ?? "";
const savedUrl = tab => tab._zenPinnedInitialState?.entry?.url || currentUrl(tab);
const withoutHash = url => url.split("#")[0];

function siteOf(url) {
  try {
    const uri = Services.io.newURI(url);
    if (!uri.schemeIs("http") && !uri.schemeIs("https")) {
      return null;
    }
    try {
      return Services.eTLD.getBaseDomain(uri);
    } catch {
      return uri.host; // IP adresi ya da localhost
    }
  } catch {
    return null;
  }
}

/** Sekmenin ait olduğu ana klasör adayları: kendi klasörü, açan sekme, aynı site. */
function findRoots(win, tab, site) {
  const seen = new Set();
  for (let t = tab; t && !seen.has(t); t = t.openerTab) {
    seen.add(t);
    const folder = t.closest?.(FOLDER);
    if (folder) {
      return [rootOf(folder)];
    }
  }
  const space = win.gZenWorkspaces.activeWorkspace;
  const roots = new Set();
  for (const folder of win.document.querySelectorAll(FOLDER)) {
    if (
      folder.getAttribute("zen-workspace-id") === space &&
      ownTabs(folder).some(t => siteOf(savedUrl(t)) === site)
    ) {
      roots.add(rootOf(folder));
    }
  }
  return [...roots];
}

function addToFolder(win, tab, folder, url) {
  const { gBrowser, gZenWindowSync } = win;
  const entry = { url, title: tab.linkedBrowser.contentTitle || tab.label };
  const image = gBrowser.getIcon(tab) || undefined;
  // Kayıtlı (sabit/essential) sekme ve bölünmüş görünümdeki sekme yerinde kalır, kopyası taşınır.
  const copy = tab.pinned || !!tab.group?.hasAttribute("split-view-group");
  let moving = tab;
  if (copy) {
    moving = gBrowser.addTab(url, {
      inBackground: true,
      skipAnimation: true,
      userContextId: tab.userContextId,
      triggeringPrincipal: tab.linkedBrowser.contentPrincipal,
    });
  }
  // Sabitlemeden önce verilmezse Zen, henüz yüklenmemiş kopyanın boş adresini kaydeder.
  moving._zenPinnedInitialState = { entry, image };
  gBrowser.pinTab(moving);
  folder.addTabs([moving]);
  if (moving.closest(FOLDER) !== folder) {
    throw new Error("sekme hedef klasöre girmedi");
  }
  gZenWindowSync.setPinnedInitialState(moving, entry, image);
  win.gZenPinnedTabManager.resetPinChangedUrl(moving);
  return copy;
}

function run(win, targets) {
  const tab = win.gBrowser.selectedTab;
  const url = currentUrl(tab);
  const site = siteOf(url);
  if (!site) {
    return { status: "unsupported", message: "Bu sayfa klasöre eklenemez" };
  }
  const roots = findRoots(win, tab, site);
  if (!roots.length) {
    return { status: "no-match", message: `${site} hiçbir klasörde kayıtlı değil` };
  }
  if (roots.length > 1) {
    const names = roots.map(r => r.label).join(", ");
    return { status: "ambiguous", message: `${site} birden fazla ana klasörde kayıtlı: ${names}` };
  }
  const [root] = roots;
  const targetId = targets[root.id];
  if (!targetId) {
    return { status: "no-target", message: `${root.label} için hedef klasör seçilmemiş` };
  }
  const folder = win.document.getElementById(targetId);
  if (!folder?.matches(FOLDER) || rootOf(folder) !== root) {
    return { status: "bad-target", message: `${root.label} için seçilen klasör artık yok, ayardan yeniden seç` };
  }
  if (ownTabs(folder).some(t => withoutHash(savedUrl(t)) === withoutHash(url))) {
    return { status: "exists", message: `Bu link ${folder.label} klasöründe zaten var` };
  }
  const copied = addToFolder(win, tab, folder, url);
  return { status: copied ? "copied" : "moved", message: `${folder.label} klasörüne eklendi` };
}

// Zen'in toast yöneticisi yalnız kendi çeviri id'lerini kabul ediyor; aynı görünümle düz metin.
function toast(win, message) {
  const doc = win.document;
  const container = doc.getElementById("zen-toast-container");
  if (!container) {
    return;
  }
  doc.getElementById("klasore-ekle-toast")?.remove();
  const box = doc.createXULElement("hbox");
  box.id = "klasore-ekle-toast";
  box.classList.add("zen-toast");
  const inner = doc.createXULElement("vbox");
  const label = doc.createXULElement("label");
  label.textContent = message;
  inner.append(label);
  box.append(inner);
  container.removeAttribute("hidden");
  container.append(box);
  win.setTimeout(() => {
    box.remove();
    if (!container.children.length) {
      container.setAttribute("hidden", true);
    }
  }, TOAST_MS);
}

this.zenFolders = class extends ExtensionAPI {
  getAPI() {
    return {
      zenFolders: {
        async list() {
          const win = browserWindow();
          const folders = [...win.document.querySelectorAll(FOLDER)];
          const depth = f => (parentFolder(f) ? depth(parentFolder(f)) + 1 : 0);
          return folders
            .filter(f => !parentFolder(f))
            .map(root => ({
              id: root.id,
              name: root.label,
              children: folders
                .filter(f => f !== root && !f.isLiveFolder && rootOf(f) === root)
                .map(f => ({ id: f.id, name: f.label, depth: depth(f) })),
            }));
        },
        async addActiveTab(targets) {
          const win = browserWindow();
          let result;
          try {
            result = run(win, targets);
          } catch (e) {
            console.error("Klasör'e ekle:", e);
            result = { status: "error", message: `Klasör'e ekle hatası: ${e.message}` };
          }
          toast(win, result.message);
          return result;
        },
      },
    };
  }
};
