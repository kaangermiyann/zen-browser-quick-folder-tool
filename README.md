# Zen Browser - Quick Folder Tool

An extension for [Zen Browser](https://zen-browser.app) that files the current tab into a sidebar folder with one keyboard shortcut. You choose one destination subfolder for each top-level folder.

Example: you set `Cart` as the destination for your `Shopping` folder, and a store is saved under `Shopping › Watches`. Press **Control+Shift+S** on one of that store's product pages and the product is added to `Cart`.

The extension's own interface is in Turkish, where it appears as "Klasör'e ekle" ("Add to folder").

## How it works

- **On a saved (pinned) tab:** the tab and its saved link stay where they are. A copy of the page opens in the background and is moved to the destination.
- **On a regular tab:** the tab itself is moved to the destination.
- The top-level folder is found from the tab's own folder, then from the tab that opened it, then from links saved for the same site. The same-site lookup only covers the active workspace.
- The tab stays put, and a notification explains why, if the link is already in the destination, the site isn't saved in any folder, the site is saved under more than one top-level folder, or no destination is set.

## Installation

1. Run `./build.sh` to create `klasore-ekle.xpi`.
2. In `about:config`, set:
   - `extensions.experiments.enabled` → `true`
   - `xpinstall.signatures.required` → `false`
3. In `about:addons`, open the gear menu, choose "Install Add-on From File" and select the `.xpi` file.
4. In the extension's settings, choose a destination for each top-level folder.

To change the shortcut, open the gear menu in `about:addons` and choose "Manage Extension Shortcuts".

> **Security:** these two settings apply to every extension, not just this one. While they are on, any unsigned extension you install can request full access to the browser, so only install `.xpi` files you trust.

## Compatibility

Tested on macOS with Zen 1.26b. The extension reaches Zen's internal folder code through an experiment API (`experiment/api.js`), so a Zen update may break it. Multiple windows and split view have not been tested.

## Tests

```sh
./build.sh && python3 test/e2e.py
```

This starts a separate headless Zen with a temporary profile and does not touch your own. It requires macOS and `/Applications/Zen.app`.
