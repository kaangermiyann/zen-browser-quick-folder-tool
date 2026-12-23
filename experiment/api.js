/* globals ExtensionAPI, ExtensionCommon, Services */
"use strict";

// The only file that touches Zen's internal folder code. If a Zen update breaks
// something, look here first.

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

// The folder's own tabs only: no subfolder tabs, no Zen placeholder tab.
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
      return uri.host; // IP address or localhost
    }
  } catch {
    return null;
  }
}

/** Candidate top-level folders for a tab: its own folder, its opener's, then same-site links. */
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
  // Saved (pinned/essential) and split-view tabs stay in place; a copy is moved instead.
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
  // Must be set before pinning, or Zen saves the blank address of the copy that hasn't loaded yet.
  moving._zenPinnedInitialState = { entry, image };
  gBrowser.pinTab(moving);
  folder.addTabs([moving]);
  if (moving.closest(FOLDER) !== folder) {
    throw new Error("the tab did not end up in the destination folder");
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
    return { status: "unsupported", message: "This page can't be added to a folder" };
  }
  const roots = findRoots(win, tab, site);
  if (!roots.length) {
    return { status: "no-match", message: `${site} isn't saved in any folder` };
  }
  if (roots.length > 1) {
    const names = roots.map(r => r.label).join(", ");
    return { status: "ambiguous", message: `${site} is saved in more than one top-level folder: ${names}` };
  }
  const [root] = roots;
  const targetId = targets[root.id];
  if (!targetId) {
    return { status: "no-target", message: `No destination folder set for ${root.label}` };
  }
  const folder = win.document.getElementById(targetId);
  if (!folder?.matches(FOLDER) || rootOf(folder) !== root) {
    return { status: "bad-target", message: `The destination for ${root.label} no longer exists. Choose a new one in settings` };
  }
  if (ownTabs(folder).some(t => withoutHash(savedUrl(t)) === withoutHash(url))) {
    return { status: "exists", message: `This link is already in ${folder.label}` };
  }
  const copied = addToFolder(win, tab, folder, url);
  return { status: copied ? "copied" : "moved", message: `Added to ${folder.label}` };
}

// Zen's toast manager only accepts its own translation ids, so show plain text in the same style.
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
            console.error("Quick Folder:", e);
            result = { status: "error", message: `Quick Folder error: ${e.message}` };
          }
          toast(win, result.message);
          return result;
        },
      },
    };
  }
};
