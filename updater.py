"""Update.exe: put it next to Storm Shield.exe and run it to get the newest release. Settings are not touched."""
import hashlib, json, os, ssl, sys, urllib.request

import truststore

RELEASES = "https://api.github.com/repos/Nothyper33/Project-Storm-Shield/releases"
TITLE = "Storm Shield updater"
NAMES = ("Storm Shield.exe", "Storm.Shield.exe")          # GitHub turns spaces in file names into dots


def newest(releases):
    """(tag, asset) of the newest published release that has the app attached. Pre-releases count."""
    for rel in releases:
        for asset in rel.get("assets", []):
            if not rel.get("draft") and asset["name"].lower().replace(".", " ").replace("_", " ") == "storm shield exe":
                return rel["tag_name"], asset
    return None


def sha256(path):
    with open(path, "rb") as fh:
        return "sha256:" + hashlib.sha256(fh.read()).hexdigest()


def fetch(url):
    # Windows checks the certificate itself. Python's own check can fail on an old, expired one that Windows skips.
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "StormShieldUpdater"}),
                                  timeout=60, context=context)


def download(asset, path, progress=lambda done: None):
    """Download to `path`, and keep it only if it is complete and matches GitHub's checksum."""
    with fetch(asset["browser_download_url"]) as r, open(path, "wb") as out:
        done = 0
        while chunk := r.read(262144):
            out.write(chunk)
            done += len(chunk)
            progress(done)
    if os.path.getsize(path) != asset["size"] or (asset.get("digest") and sha256(path) != asset["digest"]):
        os.remove(path)
        raise ValueError("The download was incomplete or damaged. Please try again.")


def main():
    import tkinter as tk
    from tkinter import messagebox
    folder = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
    root = tk.Tk()
    root.withdraw()
    try:
        with fetch(RELEASES) as r:
            found = newest(json.load(r))
        if not found:
            return messagebox.showinfo(TITLE, "There is no release with the app attached yet.")
        tag, asset = found
        target = next((p for p in (os.path.join(folder, n) for n in NAMES) if os.path.exists(p)),
                      os.path.join(folder, NAMES[0]))
        if os.path.exists(target) and asset.get("digest") == sha256(target):
            return messagebox.showinfo(TITLE, f"You already have the newest version ({tag}).")
        if not messagebox.askyesno(TITLE, f"Install {tag} into this folder?\n{folder}"):
            return
        if os.path.exists(target):
            try:
                open(target, "r+b").close()                  # fails on Windows while the app is running
            except PermissionError:
                return messagebox.showwarning(TITLE, "Close Storm Shield first, then run Update again.")
        root.deiconify()
        root.title(TITLE)
        label = tk.Label(root, text="Downloading…", padx=50, pady=30)
        label.pack()

        def progress(done):
            label.config(text=f"Downloading… {done * 100 // max(1, asset['size'])}%")
            root.update()

        download(asset, target + ".new", progress)
        if os.path.exists(target):
            os.replace(target, target + ".old")              # kept in case you want to go back
        os.replace(target + ".new", target)
        messagebox.showinfo(TITLE, f"Updated to {tag}. You can open Storm Shield now.")
    except Exception as e:
        hint = "\n\nCheck that your PC's date and time are correct." if "CERTIFICATE" in str(e) else ""
        messagebox.showerror(TITLE, f"Update failed: {e}{hint}")


if __name__ == "__main__":
    main()
