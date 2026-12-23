"use strict";

const list = document.getElementById("folders");
const status = document.getElementById("status");

async function render() {
  if (!browser.zenFolders) {
    list.textContent = "Eklenti Zen klasörlerine erişemiyor. about:config sayfasında extensions.experiments.enabled ayarını true yap ve Zen'i yeniden başlat.";
    return;
  }
  const [roots, { targets = {} }, commands] = await Promise.all([
    browser.zenFolders.list(),
    browser.storage.local.get("targets"),
    browser.commands.getAll(),
  ]);
  document.getElementById("shortcut").textContent = commands[0]?.shortcut || "atanmamış";
  list.replaceChildren();
  if (!roots.length) {
    list.textContent = "Kenar çubuğunda klasör bulunamadı.";
    return;
  }
  for (const root of roots) {
    const row = document.createElement("label");
    const select = document.createElement("select");
    select.dataset.root = root.id;
    select.append(new Option(root.children.length ? "Seçilmedi" : "Alt klasör yok", ""));
    for (const child of root.children) {
      select.append(new Option("\u2003".repeat(child.depth - 1) + child.name, child.id));
    }
    select.disabled = !root.children.length;
    select.value = targets[root.id] ?? "";
    if (select.selectedIndex < 0) select.value = ""; // seçili klasör silinmiş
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
  status.textContent = "Kaydedildi";
}

// Klasörler bu sayfa açıkken değişmiş olabilir.
window.addEventListener("focus", render);
render().catch(e => { status.textContent = `Klasörler okunamadı: ${e.message}`; });
