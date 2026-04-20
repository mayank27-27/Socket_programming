"""
ui.py — Tkinter GUI for PyStream
==================================
Two top-level windows (via ttk.Notebook / frame switching):
  1. AuthWindow   – login / register with tabbed form
  2. MainWindow   – full player UI:
       • Left panel  : Category list → Song list (treeview)
       • Centre panel: Now Playing card with animated progress bar,
                       transport controls (⏮ ▶/⏸ ⏹ ⏭), volume slider
       • Right panel : Queue list + Search bar + results treeview
       • Bottom bar  : Status / log strip

All Tk interactions happen on the main thread.
Network calls happen on worker threads; results are posted back
via root.after(0, callback) — the only safe way to update Tk from
a non-main thread.
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading


# ══════════════════════════════════════════════════════════════════════════════
#  Colour palette & fonts  (dark theme)
# ══════════════════════════════════════════════════════════════════════════════

BG        = "#0f0f1a"
BG2       = "#1a1a2e"
BG3       = "#16213e"
ACCENT    = "#e94560"
ACCENT2   = "#0f3460"
FG        = "#eaeaea"
FG2       = "#a0a0c0"
GREEN     = "#4ecca3"
YELLOW    = "#f5a623"
BORDER    = "#2a2a4a"

FONT_TITLE  = ("Segoe UI", 22, "bold")
FONT_H2     = ("Segoe UI", 14, "bold")
FONT_H3     = ("Segoe UI", 11, "bold")
FONT_BODY   = ("Segoe UI", 10)
FONT_SMALL  = ("Segoe UI",  9)
FONT_MONO   = ("Consolas",  9)
FONT_ICON   = ("Segoe UI Emoji", 14)


def _apply_dark_style():
    """Configure ttk styles for the dark theme."""
    style = ttk.Style()
    style.theme_use("clam")

    style.configure(".",
        background=BG, foreground=FG,
        fieldbackground=BG2,
        troughcolor=BG2,
        bordercolor=BORDER,
        focuscolor=ACCENT,
        font=FONT_BODY,
    )
    style.configure("TFrame",       background=BG)
    style.configure("Card.TFrame",  background=BG2, relief="flat")
    style.configure("TLabel",       background=BG,  foreground=FG)
    style.configure("Dim.TLabel",   background=BG,  foreground=FG2)
    style.configure("Card.TLabel",  background=BG2, foreground=FG)
    style.configure("Title.TLabel", background=BG,  foreground=ACCENT,
                    font=FONT_TITLE)
    style.configure("H2.TLabel",    background=BG,  foreground=FG,
                    font=FONT_H2)
    style.configure("H3.TLabel",    background=BG2, foreground=GREEN,
                    font=FONT_H3)
    style.configure("Playing.TLabel", background=BG2, foreground=GREEN,
                    font=("Segoe UI", 12, "bold"))
    style.configure("Artist.TLabel",  background=BG2, foreground=FG2,
                    font=FONT_BODY)

    # Buttons
    style.configure("TButton",
        background=ACCENT2, foreground=FG,
        borderwidth=0, focusthickness=0, padding=(10, 6),
        font=FONT_BODY,
    )
    style.map("TButton",
        background=[("active", ACCENT), ("pressed", "#c73652")],
        foreground=[("active", "#ffffff")],
    )
    style.configure("Accent.TButton",
        background=ACCENT, foreground="#ffffff", padding=(12, 7),
        font=("Segoe UI", 10, "bold"),
    )
    style.map("Accent.TButton",
        background=[("active", "#c73652"), ("pressed", "#a02040")],
    )
    style.configure("Transport.TButton",
        background=BG3, foreground=FG, padding=(8, 6),
        font=FONT_ICON, borderwidth=0,
    )
    style.map("Transport.TButton",
        background=[("active", ACCENT2)],
    )

    # Entry
    style.configure("TEntry",
        fieldbackground=BG3, foreground=FG,
        insertcolor=ACCENT, borderwidth=1,
        padding=(6, 4),
    )

    # Notebook tabs
    style.configure("TNotebook",         background=BG, borderwidth=0)
    style.configure("TNotebook.Tab",
        background=BG2, foreground=FG2,
        padding=(14, 6), borderwidth=0,
    )
    style.map("TNotebook.Tab",
        background=[("selected", BG3)],
        foreground=[("selected", ACCENT)],
    )

    # Treeview
    style.configure("Treeview",
        background=BG2, foreground=FG,
        fieldbackground=BG2, rowheight=26,
        borderwidth=0, font=FONT_BODY,
    )
    style.configure("Treeview.Heading",
        background=BG3, foreground=FG2,
        relief="flat", font=("Segoe UI", 9, "bold"),
    )
    style.map("Treeview",
        background=[("selected", ACCENT2)],
        foreground=[("selected", "#ffffff")],
    )

    # Progress bar
    style.configure("Seek.Horizontal.TProgressbar",
        troughcolor=BG3, background=ACCENT,
        thickness=6, borderwidth=0,
    )

    # Scrollbar
    style.configure("TScrollbar",
        background=BG2, troughcolor=BG,
        arrowcolor=FG2, borderwidth=0,
    )

    # Separator
    style.configure("TSeparator", background=BORDER)

    # LabelFrame
    style.configure("TLabelframe",
        background=BG2, foreground=FG2, bordercolor=BORDER,
    )
    style.configure("TLabelframe.Label",
        background=BG2, foreground=FG2, font=FONT_SMALL,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Auth Window
# ══════════════════════════════════════════════════════════════════════════════

class AuthWindow:
    """
    Blocking modal – calls on_auth(action, username, password)
    when the user submits.  action = 'LOGIN' | 'REGISTER'.
    """

    def __init__(self, on_auth):
        self.on_auth  = on_auth
        self.root     = tk.Tk()
        self.root.title("PyStream — Login")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self._center(420, 520)
        _apply_dark_style()
        self._build()

    def _center(self, w, h):
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw-w)//2}+{(sh-h)//2}")

    def _build(self):
        root = self.root

        # ── Logo ──────────────────────────────────────────────────────────────
        tk.Label(root, text="🎵", font=("Segoe UI Emoji", 48),
                 bg=BG, fg=ACCENT).pack(pady=(30, 0))
        ttk.Label(root, text="PyStream", style="Title.TLabel").pack()
        ttk.Label(root, text="Your music, everywhere",
                  style="Dim.TLabel", font=FONT_SMALL).pack(pady=(0, 16))

        # ── Notebook ──────────────────────────────────────────────────────────
        nb = ttk.Notebook(root)
        nb.pack(fill="x", padx=30, pady=8)

        login_tab = ttk.Frame(nb, style="Card.TFrame")
        reg_tab   = ttk.Frame(nb, style="Card.TFrame")
        nb.add(login_tab, text="  Login  ")
        nb.add(reg_tab,   text="  Register  ")

        self._build_form(login_tab, "LOGIN")
        self._build_form(reg_tab,   "REGISTER")

        # ── Status ────────────────────────────────────────────────────────────
        self._status_var = tk.StringVar()
        self._status_lbl = tk.Label(root, textvariable=self._status_var,
                 bg=BG, fg=ACCENT, font=FONT_SMALL, wraplength=360)
        self._status_lbl.pack(pady=6)

    def _build_form(self, parent, action):
        p = dict(padx=16, pady=6)

        ttk.Label(parent, text="Username",
                  style="Card.TLabel", font=FONT_SMALL).pack(anchor="w", **p)
        uvar = tk.StringVar()
        ue   = ttk.Entry(parent, textvariable=uvar, width=34)
        ue.pack(fill="x", padx=16, pady=(0, 4))

        ttk.Label(parent, text="Password",
                  style="Card.TLabel", font=FONT_SMALL).pack(anchor="w", **p)
        pvar = tk.StringVar()
        pe   = ttk.Entry(parent, textvariable=pvar, show="●", width=34)
        pe.pack(fill="x", padx=16, pady=(0, 12))

        label = "Login" if action == "LOGIN" else "Create Account"
        btn = ttk.Button(
            parent, text=label, style="Accent.TButton",
            command=lambda: self._submit(action, uvar.get(), pvar.get()),
        )
        btn.pack(pady=(0, 16))

        for widget in (ue, pe):
            widget.bind("<Return>",
                lambda e, a=action, u=uvar, pw=pvar:
                    self._submit(a, u.get(), pw.get()))

    def _submit(self, action, username, password):
        if not username.strip() or not password:
            self.set_status("⚠  Username and password required.", error=True)
            return
        self.set_status("Connecting…")
        self.root.update_idletasks()
        self.on_auth(action, username.strip(), password)

    def set_status(self, msg: str, error: bool = False):
        self._status_var.set(msg)
        self._status_lbl.configure(fg=ACCENT if error else GREEN)

    def destroy(self):
        self.root.destroy()

    def mainloop(self):
        self.root.mainloop()


# ══════════════════════════════════════════════════════════════════════════════
#  Main Application Window
# ══════════════════════════════════════════════════════════════════════════════

class MainWindow:
    """
    Full player UI.  Instantiated after successful login.
    *client* is the MusicClient instance (from client.py).
    """

    def __init__(self, client, username: str):
        self.client   = client
        self.username = username

        self.root = tk.Tk()
        self.root.title(f"PyStream — {username}")
        self.root.configure(bg=BG)
        self.root.geometry("1100x700")
        self.root.minsize(900, 600)
        _apply_dark_style()

        self._state        = "STOPPED"
        self._current_song = None
        self._play_busy    = False   # prevents duplicate PLAY requests

        self._build()
        self._start_progress_loop()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ══════════════════════════════════════════════════════════════════════════
    #  Layout builder
    # ══════════════════════════════════════════════════════════════════════════

    def _build(self):
        root = self.root

        # ── Top bar ───────────────────────────────────────────────────────────
        top = tk.Frame(root, bg=BG3, height=48)
        top.pack(fill="x")
        top.pack_propagate(False)

        tk.Label(top, text="🎵  PyStream", font=FONT_H2,
                 bg=BG3, fg=ACCENT).pack(side="left", padx=16)
        tk.Label(top, text=f"Welcome, {self.username}",
                 font=FONT_SMALL, bg=BG3, fg=FG2).pack(side="left", padx=4)
        ttk.Button(top, text="Logout", command=self._logout).pack(
            side="right", padx=12, pady=8)

        # ── Three-column body ─────────────────────────────────────────────────
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=(6, 0))

        body.columnconfigure(0, weight=2, minsize=210)
        body.columnconfigure(1, weight=3, minsize=320)
        body.columnconfigure(2, weight=2, minsize=220)
        body.rowconfigure(0, weight=1)

        self._build_left(body).grid(
            row=0, column=0, sticky="nsew", padx=(0, 4))
        self._build_centre(body).grid(
            row=0, column=1, sticky="nsew", padx=4)
        self._build_right(body).grid(
            row=0, column=2, sticky="nsew", padx=(4, 0))

        # ── Status bar ────────────────────────────────────────────────────────
        self._status_var = tk.StringVar(value="  Ready")
        status_bar = tk.Frame(root, bg=BG3, height=26)
        status_bar.pack(fill="x")
        status_bar.pack_propagate(False)
        tk.Label(status_bar, textvariable=self._status_var,
                 font=FONT_MONO, bg=BG3, fg=FG2).pack(side="left", padx=10)

    # ── Left: categories + song list ─────────────────────────────────────────

    def _build_left(self, parent):
        frame = tk.Frame(parent, bg=BG)

        ttk.Label(frame, text="Browse", style="H2.TLabel").pack(
            anchor="w", pady=(4, 6))

        # Category listbox
        cat_frame = tk.Frame(frame, bg=BG2, bd=0)
        cat_frame.pack(fill="x")

        tk.Label(cat_frame, text="CATEGORIES", font=FONT_H3,
                 bg=BG2, fg=GREEN).pack(anchor="w", padx=8, pady=6)

        self._cat_list = tk.Listbox(
            cat_frame,
            bg=BG2, fg=FG,
            selectbackground=ACCENT2, selectforeground=FG,
            activestyle="none", borderwidth=0, highlightthickness=0,
            font=FONT_BODY, height=7, cursor="hand2",
        )
        self._cat_list.pack(fill="x", padx=4, pady=(0, 6))
        self._cat_list.bind("<<ListboxSelect>>", self._on_cat_select)

        ttk.Button(frame, text="⟳  Refresh Categories",
                   command=self._load_categories).pack(fill="x", pady=(4, 8))

        # Song treeview
        ttk.Label(frame, text="Songs", style="H2.TLabel").pack(
            anchor="w", pady=(0, 4))

        song_frame = tk.Frame(frame, bg=BG2)
        song_frame.pack(fill="both", expand=True)

        self._song_tree = ttk.Treeview(
            song_frame, columns=("title", "artist", "dur"),
            show="headings", selectmode="browse", height=12,
        )
        self._song_tree.heading("title",  text="Title")
        self._song_tree.heading("artist", text="Artist")
        self._song_tree.heading("dur",    text="⏱")
        self._song_tree.column("title",  width=120, stretch=True)
        self._song_tree.column("artist", width=90,  stretch=True)
        self._song_tree.column("dur",    width=38,  stretch=False)
        self._song_tree.pack(fill="both", expand=True, side="left")
        self._song_tree.bind("<Double-1>", self._on_song_dbl)

        sb = ttk.Scrollbar(song_frame, orient="vertical",
                           command=self._song_tree.yview)
        self._song_tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")

        return frame

    # ── Centre: now playing card + transport ──────────────────────────────────

    def _build_centre(self, parent):
        frame = tk.Frame(parent, bg=BG)

        ttk.Label(frame, text="Now Playing", style="H2.TLabel").pack(
            anchor="w", pady=(4, 8))

        # Now-playing card
        card = tk.Frame(frame, bg=BG2, bd=0)
        card.pack(fill="x", pady=(0, 10))

        # Album art placeholder
        tk.Label(card, text="🎵", font=("Segoe UI Emoji", 56),
                 bg=BG3, fg=ACCENT, width=6, height=3).pack(pady=(20, 10))

        self._title_var  = tk.StringVar(value="No song playing")
        self._artist_var = tk.StringVar(value="—")
        self._genre_var  = tk.StringVar(value="")

        ttk.Label(card, textvariable=self._title_var,
                  style="Playing.TLabel").pack()
        ttk.Label(card, textvariable=self._artist_var,
                  style="Artist.TLabel").pack()
        ttk.Label(card, textvariable=self._genre_var,
                  style="Artist.TLabel", font=FONT_SMALL).pack(pady=(0, 10))

        # Time labels + progress bar
        prog_frame = tk.Frame(card, bg=BG2)
        prog_frame.pack(fill="x", padx=20, pady=(0, 4))

        self._elapsed_var = tk.StringVar(value="0:00")
        self._total_var   = tk.StringVar(value="0:00")

        tk.Label(prog_frame, textvariable=self._elapsed_var,
                 bg=BG2, fg=FG2, font=FONT_SMALL).pack(side="left")
        tk.Label(prog_frame, textvariable=self._total_var,
                 bg=BG2, fg=FG2, font=FONT_SMALL).pack(side="right")

        self._progress_var = tk.DoubleVar(value=0)
        self._seeking      = False   # True while user is dragging the slider

        seek_bar = tk.Scale(
            card,
            from_=0, to=100,
            orient="horizontal",
            variable=self._progress_var,
            bg=BG2, fg=ACCENT,
            troughcolor=BG3,
            activebackground=ACCENT,
            highlightthickness=0, bd=0,
            showvalue=False,
            sliderlength=12, width=6,
            length=300,
            command=self._on_seek_drag,
        )
        seek_bar.pack(fill="x", padx=20, pady=(0, 16))
        seek_bar.bind("<ButtonPress-1>",   self._on_seek_press)
        seek_bar.bind("<ButtonRelease-1>", self._on_seek_release)

        # Transport controls
        ctrl = tk.Frame(card, bg=BG2)
        ctrl.pack(pady=(0, 20))

        for icon, cmd in [
            ("⏮", self._cmd_prev),
            ("▶", self._cmd_play),
            ("⏸", self._cmd_pause),
            ("⏹", self._cmd_stop),
            ("⏭", self._cmd_skip),
        ]:
            ttk.Button(ctrl, text=icon, style="Transport.TButton",
                       command=cmd, width=3).pack(side="left", padx=3)

        # Volume slider
        vol_frame = tk.Frame(card, bg=BG2)
        vol_frame.pack(fill="x", padx=24, pady=(0, 16))
        tk.Label(vol_frame, text="🔈", bg=BG2, fg=FG2,
                 font=FONT_ICON).pack(side="left")
        self._vol_var = tk.IntVar(value=80)
        tk.Scale(
            vol_frame, from_=0, to=100, orient="horizontal",
            variable=self._vol_var, command=self._on_volume,
            bg=BG2, fg=FG2, troughcolor=BG3,
            highlightthickness=0, bd=0, showvalue=False,
            sliderlength=14, length=200,
        ).pack(side="left", fill="x", expand=True, padx=6)
        tk.Label(vol_frame, text="🔊", bg=BG2, fg=FG2,
                 font=FONT_ICON).pack(side="left")

        # State badge
        self._state_var = tk.StringVar(value="● STOPPED")
        tk.Label(card, textvariable=self._state_var,
                 bg=BG2, fg=FG2, font=FONT_SMALL).pack(pady=(0, 12))

        # Manual play-by-ID
        id_frame = ttk.LabelFrame(frame, text=" Play by Song ID ")
        id_frame.pack(fill="x", pady=6)
        id_frame.configure(style="TLabelframe")

        id_inner = tk.Frame(id_frame, bg=BG2)
        id_inner.pack(fill="x", padx=6, pady=6)

        self._play_id_var = tk.StringVar()
        id_entry = ttk.Entry(id_inner, textvariable=self._play_id_var, width=18)
        id_entry.pack(side="left", padx=(0, 6))
        id_entry.bind("<Return>", lambda e: self._play_by_id_entry())
        ttk.Button(id_inner, text="▶ Play",
                   command=self._play_by_id_entry).pack(side="left")

        return frame

    # ── Right: search + queue ─────────────────────────────────────────────────

    def _build_right(self, parent):
        frame = tk.Frame(parent, bg=BG)

        ttk.Label(frame, text="Search", style="H2.TLabel").pack(
            anchor="w", pady=(4, 6))

        srch_row = tk.Frame(frame, bg=BG)
        srch_row.pack(fill="x")

        self._search_var = tk.StringVar()
        se = ttk.Entry(srch_row, textvariable=self._search_var)
        se.pack(side="left", fill="x", expand=True, padx=(0, 6))
        se.bind("<Return>", lambda e: self._do_search())
        ttk.Button(srch_row, text="🔍", command=self._do_search,
                   width=3).pack(side="left")

        # Search results treeview
        res_frame = tk.Frame(frame, bg=BG2)
        res_frame.pack(fill="x", pady=(6, 0))

        self._res_tree = ttk.Treeview(
            res_frame, columns=("id", "title", "artist"),
            show="headings", selectmode="browse", height=7,
        )
        self._res_tree.heading("id",     text="ID")
        self._res_tree.heading("title",  text="Title")
        self._res_tree.heading("artist", text="Artist")
        self._res_tree.column("id",     width=70,  stretch=False)
        self._res_tree.column("title",  width=110, stretch=True)
        self._res_tree.column("artist", width=90,  stretch=True)
        self._res_tree.pack(fill="x", side="left")
        self._res_tree.bind("<Double-1>", self._on_result_dbl)

        rscroll = ttk.Scrollbar(res_frame, orient="vertical",
                                command=self._res_tree.yview)
        self._res_tree.configure(yscrollcommand=rscroll.set)
        rscroll.pack(side="right", fill="y")

        ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=10)

        # Queue
        ttk.Label(frame, text="Queue", style="H2.TLabel").pack(
            anchor="w", pady=(0, 4))

        q_btn_row = tk.Frame(frame, bg=BG)
        q_btn_row.pack(fill="x", pady=(0, 6))
        ttk.Button(q_btn_row, text="⟳ Refresh",
                   command=self._load_queue).pack(side="left", padx=(0, 6))
        ttk.Button(q_btn_row, text="＋ Add Selected",
                   command=self._queue_add_selected).pack(side="left")

        q_frame = tk.Frame(frame, bg=BG2)
        q_frame.pack(fill="both", expand=True)

        self._queue_tree = ttk.Treeview(
            q_frame, columns=("pos", "title", "artist"),
            show="headings", selectmode="browse", height=8,
        )
        self._queue_tree.heading("pos",    text="#")
        self._queue_tree.heading("title",  text="Title")
        self._queue_tree.heading("artist", text="Artist")
        self._queue_tree.column("pos",    width=28,  stretch=False)
        self._queue_tree.column("title",  width=120, stretch=True)
        self._queue_tree.column("artist", width=90,  stretch=True)
        self._queue_tree.pack(fill="both", expand=True, side="left")

        qscroll = ttk.Scrollbar(q_frame, orient="vertical",
                                command=self._queue_tree.yview)
        self._queue_tree.configure(yscrollcommand=qscroll.set)
        qscroll.pack(side="right", fill="y")

        return frame

    # ══════════════════════════════════════════════════════════════════════════
    #  Async data loaders
    # ══════════════════════════════════════════════════════════════════════════

    def _run_async(self, fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    def _load_categories(self):
        def _work():
            self._set_status("Loading categories…")
            resp = self.client.cmd_list_categories()
            def _ui():
                self._cat_list.delete(0, "end")
                if resp and resp.get("status") == "OK":
                    for c in resp["data"]["categories"]:
                        self._cat_list.insert("end", f"  {c}")
                    self._set_status(
                        f"{len(resp['data']['categories'])} categories loaded")
                else:
                    self._set_status("Failed to load categories", error=True)
            self.root.after(0, _ui)
        self._run_async(_work)

    def _load_songs(self, category: str):
        def _work():
            self._set_status(f"Loading {category}…")
            resp = self.client.cmd_list_songs(category)
            def _ui():
                for row in self._song_tree.get_children():
                    self._song_tree.delete(row)
                if resp and resp.get("status") == "OK":
                    for s in resp["data"]["songs"]:
                        m, sec = divmod(s.get("duration", 0), 60)
                        self._song_tree.insert("", "end",
                            iid=s["id"],
                            values=(s["title"], s["artist"],
                                    f"{m}:{sec:02d}"),
                        )
                    self._set_status(
                        f"{len(resp['data']['songs'])} songs in {category}")
                else:
                    self._set_status("Failed to load songs", error=True)
            self.root.after(0, _ui)
        self._run_async(_work)

    def _do_search(self):
        query = self._search_var.get().strip()
        if not query:
            return
        def _work():
            self._set_status(f"Searching '{query}'…")
            resp = self.client.cmd_search(query)
            def _ui():
                for row in self._res_tree.get_children():
                    self._res_tree.delete(row)
                if resp and resp.get("status") == "OK":
                    results = resp["data"]["results"]
                    for s in results:
                        self._res_tree.insert("", "end",
                            iid=s["id"],
                            values=(s["id"], s["title"], s["artist"]))
                    self._set_status(
                        f"{len(results)} result(s) for '{query}'")
                else:
                    self._set_status("Search failed", error=True)
            self.root.after(0, _ui)
        self._run_async(_work)

    def _load_queue(self):
        def _work():
            resp = self.client.cmd_queue_list()
            def _ui():
                for row in self._queue_tree.get_children():
                    self._queue_tree.delete(row)
                if resp and resp.get("status") == "OK":
                    for i, s in enumerate(resp["data"]["queue"], 1):
                        self._queue_tree.insert("", "end",
                            values=(i, s["title"], s["artist"]))
                    self._set_status(
                        f"Queue: {len(resp['data']['queue'])} song(s)")
            self.root.after(0, _ui)
        self._run_async(_work)

    # ══════════════════════════════════════════════════════════════════════════
    #  Transport handlers
    # ══════════════════════════════════════════════════════════════════════════

    def _play_song(self, song_id: str):
        if self._play_busy:
            return
        self._play_busy = True
        def _work():
            self._set_status(f"Streaming {song_id}…")
            resp = self.client.cmd_play(song_id)
            def _ui():
                self._play_busy = False
                if resp and resp.get("status") == "OK":
                    song = resp["data"].get("song", {})
                    self._current_song = song
                    self._state = "PLAYING"
                    self._update_now_playing(song)
                    self._set_state("PLAYING")
                    self._set_status(
                        f"▶  {song.get('title','?')} — {song.get('artist','?')}")
                else:
                    msg = (resp.get("message", "Error")
                           if resp else "No response from server")
                    self._set_status(msg, error=True)
                    messagebox.showerror("Playback Error", msg,
                                         parent=self.root)
            self.root.after(0, _ui)
        self._run_async(_work)

    def _cmd_play(self):
        if self._state == "PAUSED":
            def _work():
                self.client.send_resume()
                self.client.player.resume()
                self.root.after(0, lambda: self._set_state("PLAYING"))
            self._run_async(_work)
            return
        sel = self._song_tree.selection() or self._res_tree.selection()
        if sel:
            self._play_song(sel[0])
        else:
            messagebox.showinfo("Play",
                "Double-click a song, or select one and press ▶",
                parent=self.root)

    def _cmd_pause(self):
        if self._state != "PLAYING":
            return
        def _work():
            self.client.send_pause()
            self.client.player.pause()
            self.root.after(0, lambda: self._set_state("PAUSED"))
        self._run_async(_work)

    def _cmd_stop(self):
        def _work():
            self.client.send_stop()
            self.client.player.stop()
            def _ui():
                self._set_state("STOPPED")
                self._title_var.set("No song playing")
                self._artist_var.set("—")
                self._genre_var.set("")
                self._progress_var.set(0)
                self._elapsed_var.set("0:00")
                self._total_var.set("0:00")
                self._current_song = None
            self.root.after(0, _ui)
        self._run_async(_work)

    def _cmd_skip(self):
        self._cmd_stop()

    def _cmd_prev(self):
        messagebox.showinfo("Previous",
            "Previous track is not supported in this demo.\n"
            "Stop and select a song manually.",
            parent=self.root)

    def _play_by_id_entry(self):
        sid = self._play_id_var.get().strip()
        if sid:
            self._play_song(sid)
        else:
            messagebox.showinfo("Play by ID",
                "Enter a song ID, e.g.  jazz_001",
                parent=self.root)

    def _queue_add_selected(self):
        sel = (self._song_tree.selection() or
               self._res_tree.selection())
        if not sel:
            messagebox.showinfo("Queue",
                "Select a song first.", parent=self.root)
            return
        song_id = sel[0]
        def _work():
            resp = self.client.cmd_queue_add(song_id)
            def _ui():
                if resp and resp.get("status") == "OK":
                    self._set_status(
                        f"Added {song_id} to queue "
                        f"(length {resp['data'].get('queue_length', 0)})")
                    self._load_queue()
                else:
                    self._set_status("Queue add failed", error=True)
            self.root.after(0, _ui)
        self._run_async(_work)

    # ══════════════════════════════════════════════════════════════════════════
    #  Tk event handlers
    # ══════════════════════════════════════════════════════════════════════════

    def _on_cat_select(self, _event):
        sel = self._cat_list.curselection()
        if sel:
            self._load_songs(self._cat_list.get(sel[0]).strip())

    def _on_song_dbl(self, _event):
        sel = self._song_tree.selection()
        if sel:
            self._play_song(sel[0])

    def _on_result_dbl(self, _event):
        sel = self._res_tree.selection()
        if sel:
            self._play_song(sel[0])

    def _on_seek_press(self, _event):
        """User started dragging — freeze the tick loop from fighting the slider."""
        self._seeking = True

    def _on_seek_drag(self, _val):
        """Called continuously while dragging — update time label only."""
        if not self._seeking:
            return
        pct = self._progress_var.get() / 100.0
        dur = self.client.player.duration()
        if dur > 0:
            elapsed = pct * dur
            s = int(elapsed)
            self._elapsed_var.set(f"{s // 60}:{s % 60:02d}")

    def _on_seek_release(self, _event):
        """User released — commit the seek position to pygame."""
        self._seeking = False
        if not self.client.player.is_playing():
            return
        pct     = self._progress_var.get() / 100.0
        dur     = self.client.player.duration()
        if dur > 0:
            target = pct * dur
            self.client.player.seek(target)

    def _on_volume(self, val):
        try:
            import pygame
            pygame.mixer.music.set_volume(int(val) / 100.0)
        except Exception:
            pass

    def _on_close(self):
        if messagebox.askokcancel("Quit", "Logout and exit PyStream?",
                                   parent=self.root):
            self._run_async(self.client.send_logout)
            self.root.after(500, self.root.destroy)

    def _logout(self):
        self._on_close()

    # ══════════════════════════════════════════════════════════════════════════
    #  UI state helpers
    # ══════════════════════════════════════════════════════════════════════════

    def _update_now_playing(self, song: dict):
        self._title_var.set(song.get("title", "—"))
        self._artist_var.set(song.get("artist", "—"))
        self._genre_var.set(f"🎵  {song.get('genre', '')}")
        m, s = divmod(song.get("duration", 0), 60)
        self._total_var.set(f"{m}:{s:02d}")

    def _set_state(self, state: str):
        self._state = state
        label = {"PLAYING": "▶  PLAYING",
                 "PAUSED":  "⏸  PAUSED",
                 "STOPPED": "●  STOPPED"}.get(state, state)
        self._state_var.set(label)

    def _set_status(self, msg: str, error: bool = False):
        self.root.after(0, lambda: self._status_var.set(f"  {msg}"))

    # ══════════════════════════════════════════════════════════════════════════
    #  Progress bar — polls player every 500 ms
    # ══════════════════════════════════════════════════════════════════════════

    def _start_progress_loop(self):
        self._tick_progress()

    def _tick_progress(self):
        player = self.client.player
        elapsed = player.elapsed_seconds()
        dur     = player.duration()

        # Update progress bar — skip if user is actively dragging
        if not self._seeking:
            prog = (elapsed / dur * 100) if dur > 0 else 0
            self._progress_var.set(prog)

        # Update elapsed / total labels
        def _fmt(s):
            s = int(s)
            return f"{s // 60}:{s % 60:02d}"

        self._elapsed_var.set(_fmt(elapsed))
        if dur > 0:
            self._total_var.set(_fmt(dur))

        # Sync play state: only mark STOPPED when pygame is truly done
        if player.is_playing():
            if self._state == "STOPPED":
                np = self.client.get_now_playing_local()
                if np:
                    song = np.get("song") or np
                    self._current_song = song
                    self._update_now_playing(song)
                    self._set_state("PLAYING")
        else:
            if self._state == "PLAYING":
                self._set_state("STOPPED")

        self.root.after(500, self._tick_progress)

    # ══════════════════════════════════════════════════════════════════════════
    #  Entry point
    # ══════════════════════════════════════════════════════════════════════════

    def run(self):
        self._load_categories()
        self.root.mainloop()