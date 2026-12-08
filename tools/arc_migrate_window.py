"""Profile picker for Arc workspace imports."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from tools.arc_migrate import SCOPE, default_arc_folder, open_staged, preview, stage
from tools.arc_easels import preview_easels, save_easels


def run(browser=None, initial_source=None, *, macos=False):
    window = tk.Tk()
    window.title("Import from Arc · Browsr")
    window.minsize(780, 540)
    frame = ttk.Frame(window, padding=18)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(4, weight=1)
    mac_folder = Path.home() / "Library/Application Support/Arc"
    default = mac_folder if macos else default_arc_folder()
    initial = initial_source or (default if default and (default / "StorableSidebar.json").is_file() else None)
    source = tk.StringVar(value=str(initial or ""))
    status = tk.StringVar(value="Choose your Arc folder, verified workspace ZIP or Arc Markdown export.")
    extras = tk.BooleanVar(value=False)
    sites = tk.BooleanVar(value=False)
    ttk.Label(frame, text="Import from Arc",
              font=("Helvetica Neue" if macos else "Segoe UI", 17, "bold")).grid(sticky="w")
    scope = ("Preview the Spaces and tabs in your Arc workspace before opening them in a separate Browsr workspace. "
             "You can also save an exported Easels collection." if macos else SCOPE)
    ttk.Label(frame, text=scope, wraplength=760).grid(row=1, sticky="ew", pady=(5, 12))
    source_row = ttk.Frame(frame)
    source_row.grid(row=2, sticky="ew")
    source_row.columnconfigure(0, weight=1)
    ttk.Label(source_row, textvariable=source, wraplength=475).grid(row=0, column=0, sticky="w")
    buttons = []
    staged = {}
    verified = None
    busy = False
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=1) as worker:
        def enable():
            for button in buttons:
                button.state(["!disabled"] if not busy else ["disabled"])
            selected = tree.selection()
            if not macos:
                from tools.arc_sites import eligible
                available = verified and eligible(verified.source) and selected and all(
                    verified.profile_folders[int(n) - 1] for n in selected)
                site_check.state(["!disabled"] if available and not busy else ["disabled"])
                if not available:
                    sites.set(False)
            if not verified or not selected or not all(verified.profile_folders[int(n) - 1] for n in selected):
                check.state(["disabled"])
                extras.set(False)
            stage_button.state(["!disabled"] if not busy and verified and tree.selection() else ["disabled"])
            open_button.state(["!disabled"] if not busy and len(selected) == 1
                              and int(selected[0]) in staged else ["disabled"])

        def task(message, action, done):
            nonlocal busy
            busy = True
            status.set(message)
            enable()
            future = worker.submit(action)

            def poll():
                nonlocal busy
                if not future.done():
                    window.after(100, poll)
                    return
                busy = False
                try:
                    done(future.result())
                except Exception as error:
                    status.set(str(error))
                    messagebox.showerror("Arc import", str(error), parent=window)
                enable()
            window.after(100, poll)

        def load(path):
            nonlocal verified
            if not path:
                return
            source.set(str(path))
            sites.set(False)
            verified = None
            staged.clear()
            tree.delete(*tree.get_children())

            def show(result):
                nonlocal verified
                verified = result
                for card in result.cards:
                    held = card["held_sidebar"] + card["unassigned_sidebar"] + card["held_archive"]
                    tree.insert("", "end", iid=str(card["number"]), text=card["profile"], values=(
                        ", ".join(card["spaces"]), card["favorites"], card["pins"], card["today"],
                        card["folders"], card["splits"], card["archive"], held))
                tree.selection_set(tree.get_children())
                missing = " Missing source files: " + ", ".join(result.missing) if result.missing else ""
                status.set(" ".join(["Preview verified.", *result.notes,
                                     "Select profiles to stage, then choose a new destination."]) + missing)
            scratch = Path(tempfile.mkdtemp(dir=tmp))
            if macos:
                from tools.macos_arc_importer import preview_portable
                reader = preview_portable
            else:
                reader = preview
            task("Verifying the workspace…", lambda: reader(Path(path), scratch), show)

        def choose_folder():
            load(filedialog.askdirectory(title="Choose the Arc workspace folder", parent=window))

        def choose_file():
            load(filedialog.askopenfilename(title="Choose an Arc export or workspace backup",
                 filetypes=[("Arc exports and backups", "*.md *.zip"), ("Arc Markdown export", "*.md"),
                            ("Workspace ZIP", "*.zip")], parent=window))

        def open_saved_workspace():
            from tools.macos_arc_importer import reopen
            path = filedialog.askdirectory(title="Open an imported Browsr Profile folder", parent=window)
            if path:
                task("Opening saved workspace…", lambda: reopen(browser, Path(path)),
                     lambda _: status.set("Opened the imported Browsr workspace."))

        def choose_easels():
            path = filedialog.askopenfilename(title="Choose your exported Arc Easels ZIP",
                filetypes=[("Easels ZIP", "*.zip")], parent=window)
            if not path:
                return
            scratch = Path(tempfile.mkdtemp(dir=tmp))

            def choose_destination(collection):
                status.set(f"Easel export contains {len(collection.pages)} HTML pages and "
                           f"{len(collection.entries)} files. All pages stayed closed.")
                target = filedialog.asksaveasfilename(title="Name a new folder for the offline Easel collection",
                    initialfile="Browsr Easels", confirmoverwrite=False, parent=window)
                if target:
                    saver = save_easels
                    if macos:
                        from tools.macos_arc_importer import save_collection
                        saver = save_collection
                    task("Saving the verified Easel archive…", lambda: saver(collection, Path(target)),
                         lambda saved: status.set(f"Saved {len(collection.pages)} HTML pages in {saved}. "
                                                 "Inventory.json lists the pages and assets."))
            task("Checking the Easel export…", lambda: preview_easels(Path(path), scratch), choose_destination)

        choices = [("Export or ZIP…", choose_file), ("Save Easels ZIP…", choose_easels)]
        choices.insert(0, ("Arc folder…", choose_folder))
        if macos:
            choices.append(("Open saved workspace…", open_saved_workspace))
        for i, (label, action) in enumerate(choices):
            button = ttk.Button(source_row, text=label, command=action)
            button.grid(row=0, column=i + 1, padx=(5, 0))
            buttons.append(button)
        ttk.Label(frame, text="Profiles and Spaces").grid(row=3, sticky="w", pady=(16, 6))
        columns = ["Spaces", "Favorites", "Pins", "Today", "Folders", "Splits", "Archive", "Held*"]
        tree = ttk.Treeview(frame, columns=columns, selectmode="extended", height=8)
        tree.grid(row=4, sticky="nsew")
        tree.heading("#0", text="Profile")
        tree.column("#0", width=100, minwidth=80)
        for name in columns:
            tree.heading(name, text=name)
            tree.column(name, width=205 if name == "Spaces" else 62,
                        minwidth=55, stretch=name == "Spaces", anchor="w" if name == "Spaces" else "center")
        tree.bind("<<TreeviewSelect>>", lambda event: enable())
        def details():
            if not verified:
                return
            from tools.arc_migrate import describe
            text = "\n\n".join(describe(verified.cards[int(s) - 1]) for s in tree.selection())
            if text:
                messagebox.showinfo("Profile details", text, parent=window)
        tree.bind("<Double-1>", lambda event: details())
        ttk.Label(frame, text="*Held includes unassigned records. Double-click a profile for its full Space list and counts.",
                  wraplength=760).grid(row=5, sticky="w", pady=(6, 0))
        check = ttk.Checkbutton(frame, text="Also import Chromium bookmarks, history and download records",
                                variable=extras)
        check.grid(row=6, sticky="w", pady=10)
        buttons.append(check)
        if not macos:
            site_check = ttk.Checkbutton(frame, variable=sites,
                text="Keep me signed in where possible (local Arc cookies on this PC only)")
            site_check.grid(row=7, sticky="w")
        ttk.Label(frame, textvariable=status, wraplength=760).grid(row=8, sticky="ew", pady=8)
        actions = ttk.Frame(frame)
        actions.grid(row=9, sticky="e")

        def save():
            numbers = [int(n) for n in tree.selection()]
            keep = sites.get() and not macos
            if keep:
                from tools.arc_sites import private_destination
                labels = "\n".join(verified.cards[n-1]["profile"] for n in numbers)
                if not messagebox.askyesno("Import private site data?",
                        f"Selected Arc profiles\n{labels}\n\nQuit Arc first. Anyone using these Browsr profiles "
                        "may access your signed-in sites. Compatible persistent cookies and their Windows-protected "
                        "encryption key will stay in a new local workspace. Do not share it. Passwords, session-only "
                        "and app-bound cookies are excluded. Sites may require verification. Continue?",
                        default="no", parent=window):
                    return
                try:
                    target = private_destination()
                except (OSError, ValueError) as error:
                    messagebox.showerror("Private workspace", str(error), parent=window)
                    return
            else:
                target = filedialog.asksaveasfilename(title="Name a new private folder for your Browsr profiles",
                    initialfile="Browsr import", confirmoverwrite=False, parent=window)
            if not target:
                return
            include = extras.get()
            def finished(paths):
                staged.update(zip(sorted(numbers), paths))
                if keep:
                    import json
                    sites.set(False)
                    report = json.loads((target / "Import summary.json").read_bytes())
                    lines = [f"{p['profile']} — {p['site_cookies']['copied']} copied, "
                             f"{p['site_cookies']['skipped']} skipped" for p in report["profiles"]]
                    messagebox.showinfo("Site cookies", "\n".join(lines) +
                        "\n\nSign-ins are unverified. Open each profile and check your accounts.", parent=window)
                status.set(f"Staged {len(paths)} profile(s) in {target}. "
                           "Select one profile and choose Open in Browsr when you want its pages to load.")
            if macos:
                from tools.macos_arc_importer import stage_portable
                action = lambda: stage_portable(verified, Path(target), numbers, include)
            else:
                action = lambda: stage(verified, Path(target), numbers, include, sites=keep)
            task("Staging selected profiles…", action, finished)

        def launch():
            number = int(tree.selection()[0])
            exe = browser or filedialog.askopenfilename(title="Choose the built Browsr executable",
                filetypes=[("Windows executable", "*.exe")], parent=window)
            card = verified.cards[number - 1]
            count = card["pins"] + card["today"] + card["favorites"]
            if exe and messagebox.askokcancel("Open imported pages",
                    f"Open {card['profile']} in Browsr with {count} live tabs?", parent=window):
                try:
                    open_staged(Path(exe), staged[number])
                except (ValueError, OSError) as error:
                    messagebox.showerror("Browsr launch", str(error), parent=window)
                    return
                staged.pop(number)
                status.set("Browsr was launched with the staged profile.")
                enable()
        open_button = ttk.Button(actions, text="Open in Browsr…", command=launch)
        open_button.pack(side="left", padx=8)
        stage_button = ttk.Button(actions, text="Stage selected profiles…", command=save)
        stage_button.pack(side="left")
        enable()
        if source.get():
            window.after_idle(lambda: load(source.get()))
        window.mainloop()
