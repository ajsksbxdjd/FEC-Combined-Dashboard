# Installing KatoScan

KatoScan counts Hookworm and *Trichuris* eggs in Kato-Katz photos. It runs entirely on your own laptop: no internet connection, account or server is needed, and your photos never leave the computer.

## Which file do I need?

| Your laptop | Download |
|---|---|
| **Windows** (any: Intel, AMD or ARM / Snapdragon) | `KatoScan-Setup-Windows.exe` |
| **Mac** (any: Apple M1/M2/M3/M4 or Intel) | `KatoScan-Mac.dmg` |

If you can't run installers on your Windows laptop (e.g. a work laptop), use `KatoScan-Windows.zip` instead: see "Without installing" below.

---

## Windows

1. Double-click **KatoScan-Setup-Windows.exe**.
2. Windows may show a blue box **"Windows protected your PC"**. This appears for any app that isn't from a big publisher. Click **More info**, then **Run anyway**.
3. Click **Next** through the installer (no administrator password needed), then **Finish**. The app opens.
4. Next time, open **KatoScan** from the Start menu or the desktop shortcut.

**Without installing:** right-click `KatoScan-Windows.zip` → **Extract All…**, open the extracted **KatoScan** folder and double-click **KatoScan.exe** (the one with the egg icon). Keep the whole folder together; the .exe doesn't work on its own.

## Mac

1. Double-click **KatoScan-Mac.dmg**. In the window that opens, drag **KatoScan** onto the **Applications** folder.
2. Open **Applications** and double-click **KatoScan**. The first time, the Mac says it **can't check the app for malicious software** and won't open it. This is because the app isn't registered with Apple (that needs a paid developer account). To allow it, once:
   - Open **System Settings → Privacy & Security**, scroll down to the message about "KatoScan" and click **Open Anyway**. Enter your password if asked, then click **Open Anyway** again.
   - On older Macs (macOS 14 or earlier) you can instead right-click (or Control-click) the app → **Open** → **Open**.
3. From then on it opens normally (Launchpad, Applications, or the Dock).

If the Mac says the app **"is damaged and can't be opened"**, open **Terminal** (Applications → Utilities) and paste this line, then press Return and open the app again:

```
xattr -dr com.apple.quarantine "/Applications/KatoScan.app"
```

---

## Using it

The app opens in its own window and works exactly like the dashboard: create a batch, drop in photos or a ZIP, review the boxes, and download the Excel / CSV report (the app asks where to save it).

- The first start takes a few seconds while the egg model loads.
- On a slower laptop, a batch of ~200 photos can take a few minutes; the progress bar shows how far it is.
- Closing the window closes the app.

## Where are my batches?

Your batches (photos, boxes and review decisions) are saved on your laptop, separately from the app, so updating or reinstalling the app keeps them:

- **Windows:** `%LOCALAPPDATA%\KatoScan` (paste into the File Explorer address bar)
- **Mac:** `~/Library/Application Support/KatoScan` (Finder → Go → Go to Folder…)

To start fresh or free up space, delete batches in the app, or delete that folder while the app is closed.

## Updating and removing

- **Update:** install the new version the same way. Your batches stay.
- **Used the app when it was called FEC Combined?** On Windows the KatoScan installer replaces it. On a Mac, install KatoScan and open it once, then drag the old FEC Combined from Applications to the Bin. Your batches move over by themselves.
- **Remove:** easiest is **Storage** (top right of the main page) → **Uninstall the app**, which removes the app and all its batches. Or: Windows: Settings → Apps → KatoScan → Uninstall (it asks whether to delete your batches). Mac: drag KatoScan from Applications to the Bin; your batches folder (above) stays, so delete it too if you don't need it.

## Something went wrong?

Send the file `logs/app.log` from the batches folder above to whoever gave you the app.
