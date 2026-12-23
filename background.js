"use strict";

browser.commands.onCommand.addListener(async command => {
  if (command !== "add-to-folder") return;
  if (!browser.zenFolders) {
    // Experiment APIs are disabled in about:config; the settings page explains what to do.
    await browser.runtime.openOptionsPage();
    return;
  }
  const { targets = {} } = await browser.storage.local.get("targets");
  await browser.zenFolders.addActiveTab(targets);
});
