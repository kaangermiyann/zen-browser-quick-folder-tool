"use strict";

browser.commands.onCommand.addListener(async command => {
  if (command !== "add-to-folder") return;
  if (!browser.zenFolders) {
    // about:config'de köprü izni kapalı; ayar sayfası ne yapılacağını anlatır.
    await browser.runtime.openOptionsPage();
    return;
  }
  const { targets = {} } = await browser.storage.local.get("targets");
  await browser.zenFolders.addActiveTab(targets);
});
