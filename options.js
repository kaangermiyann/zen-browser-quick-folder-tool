"use strict";

const list = document.getElementById("folders");
const status = document.getElementById("status");

async function render() {
  if (!browser.zenFolders) {
    list.textContent = "The extension can't access Zen folders. In about:config, set extensions.experiments.enabled to true and restart Zen.";
    return;
  }
  const [roots, { targets = {} }, commands] = await Promise.all([
    browser.zenFolders.list(),
    browser.storage.local.get("targets"),
    browser.commands.getAll(),
  ]);
  document.getElementById("shortcut").textContent = commands[0]?.shortcut || "not set";
  list.replaceChildren();
  if (!roots.length) {
    list.textContent = "No folders found in the sidebar.";
    return;
  }
  for (const root of roots) {
    const row = document.createElement("label");
    const select = document.createElement("select");
    select.dataset.root = root.id;
    select.append(new Option(root.children.length ? "Not set" : "No subfolders", ""));
    for (const child of root.children) {
      select.append(new Option("\u2003".repeat(child.depth - 1) + child.name, child.id));
    }
    select.disabled = !root.children.length;
    select.value = targets[root.id] ?? "";
    if (select.selectedIndex < 0) select.value = ""; // the chosen folder was deleted
    select.addEventListener("change", () => save(root.id, select.value));
    row.append(root.name, select);
    list.append(row);
  }
}

async function save(rootId, targetId) {
  const { targets = {} } = await browser.storage.local.get("targets");
  if (targetId) targets[rootId] = targetId;
  else delete targets[rootId];
  await browser.storage.local.set({ targets });
  status.textContent = "Saved";
}

// Folders may have changed while this page was open.
window.addEventListener("focus", render);
render().catch(e => { status.textContent = `Couldn't read folders: ${e.message}`; });
