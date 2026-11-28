"""Farben und Stile im Design der PaddyOS-Programme (wie PaddyOS Studio).

`apply(root, colors)` richtet alle ttk-Stile ein, damit jedes Fenster gleich aussieht.
"""
import sys

DARK = dict(background="#0A0A0A", surface="#171717", border="#343434", foreground="#F5F5F5",
            muted="#B6B6B6", accent="#FF3344", raised="#242424", selected="#41171B",
            pressed="#363636", hover="#292929", scroll="#676767", scroll_hover="#888888",
            nav_selected="#301518", nav_selected_text="#FF7884",
            warning="#FFC46B", danger="#FF939B", success="#80D7A4", check="#A80710",
            disabled="#7A7A7A", text_selection="#633039", console="#000000")
LIGHT = dict(background="#F6F6F7", surface="#FFFFFF", border="#C9C9CE", foreground="#16161A",
             muted="#5B5B63", accent="#D91E36", raised="#E9E9EC", selected="#FADDE1",
             pressed="#D3D3D8", hover="#E2E2E6", scroll="#A9A9B0", scroll_hover="#8D8D95",
             nav_selected="#FBE3E6", nav_selected_text="#B5132A",
             warning="#9A5B00", danger="#B5132A", success="#17703B", check="#D91E36",
             disabled="#9C9CA3", text_selection="#F4C2C9", console="#FFFFFF")

FONT = "Segoe UI"
MONO = "Consolas"
# Einheitliche Abstände (Pixel): Fensterrand und Abstand zwischen Blöcken.
PAD_WINDOW = 24
PAD_BLOCK = 14


def windows_uses_light():
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 1
    except OSError:
        return False


def palette(mode):
    """mode: 'dark', 'light' oder 'system' (folgt Windows)."""
    if mode == "system":
        mode = "light" if windows_uses_light() else "dark"
    return dict(LIGHT if mode == "light" else DARK)


def apply(root, colors):
    from tkinter import ttk

    bg, surface, border = colors["background"], colors["surface"], colors["border"]
    fg, muted, accent = colors["foreground"], colors["muted"], colors["accent"]
    raised, disabled = colors["raised"], colors["disabled"]
    root.configure(background=bg)
    style = ttk.Style(root)
    if style.theme_use() != "clam":
        style.theme_use("clam")
    style.configure(".", background=bg, foreground=fg, font=(FONT, 10), focuscolor=accent)
    style.configure("TFrame", background=bg)
    style.configure("TLabel", background=bg, foreground=fg)
    style.configure("Title.TLabel", font=(FONT, 22, "bold"))
    style.configure("Heading.TLabel", font=(FONT, 14, "bold"))
    style.configure("Section.TLabel", font=(FONT, 12, "bold"))
    style.configure("Muted.TLabel", foreground=muted)
    style.configure("Success.TLabel", foreground=colors["success"])
    style.configure("Warning.TLabel", foreground=colors["warning"])
    style.configure("Danger.TLabel", foreground=colors["danger"])

    # Karten: eine etwas hellere Fläche mit dünnem Rahmen
    style.configure("Card.TFrame", background=surface, bordercolor=border, lightcolor=border,
                    darkcolor=border, borderwidth=1, relief="solid")
    style.configure("Card.TLabel", background=surface, foreground=fg)
    style.configure("Card.Muted.TLabel", background=surface, foreground=muted)
    style.configure("Card.Value.TLabel", background=surface, foreground=fg, font=(FONT, 10, "bold"))
    style.configure("Card.TCheckbutton", background=surface, foreground=fg, indicatorbackground=bg,
                    indicatorforeground=fg, focuscolor=accent, padding=(3, 3))
    style.map("Card.TCheckbutton", background=[("active", surface)],
              indicatorbackground=[("selected", colors["check"])], indicatorforeground=[("selected", "#FFFFFF")])

    style.configure("TButton", background=surface, foreground=fg, bordercolor=border,
                    lightcolor=surface, darkcolor=surface, padding=(11, 7), focusthickness=1)
    style.map("TButton", background=[("disabled", bg), ("pressed", colors["pressed"]), ("active", colors["hover"])],
              foreground=[("disabled", disabled)], bordercolor=[("focus", accent)],
              lightcolor=[("focus", accent)], darkcolor=[("focus", accent)])
    # Hauptknopf: die eine wichtigste Aktion einer Seite
    style.configure("Primary.TButton", background=colors["check"], foreground="#FFFFFF", bordercolor=colors["check"],
                    lightcolor=colors["check"], darkcolor=colors["check"], padding=(16, 8))
    style.map("Primary.TButton", background=[("disabled", raised), ("pressed", accent), ("active", accent)],
              foreground=[("disabled", disabled)], bordercolor=[("disabled", border), ("focus", fg)],
              lightcolor=[("disabled", raised), ("focus", fg)], darkcolor=[("disabled", raised), ("focus", fg)])
    # Seitenleiste und Schrittleiste
    for name, base, extra in (("SideNav", surface, {"anchor": "w"}), ("Step", bg, {})):
        style.configure(f"{name}.TButton", background=base, foreground=muted, bordercolor=base if name == "SideNav" else border,
                        lightcolor=base, darkcolor=base, padding=(11, 7), **extra)
        style.map(f"{name}.TButton", background=[("pressed", colors["pressed"]), ("active", colors["hover"])],
                  foreground=[("disabled", disabled), ("active", fg)], bordercolor=[("focus", accent)])
        style.configure(f"Selected.{name}.TButton", background=colors["nav_selected"],
                        foreground=colors["nav_selected_text"],
                        bordercolor=colors["nav_selected"] if name == "SideNav" else accent,
                        lightcolor=colors["nav_selected"], darkcolor=colors["nav_selected"])
        style.map(f"Selected.{name}.TButton", background=[("active", colors["nav_selected"])],
                  foreground=[("active", colors["nav_selected_text"])])
    style.configure("Done.Step.TButton", foreground=colors["success"])

    style.configure("Side.TFrame", background=surface)
    style.configure("Side.TLabel", background=surface, foreground=fg, font=(FONT, 11, "bold"))
    style.configure("Side.Muted.TLabel", background=surface, foreground=muted, font=(FONT, 9))

    style.configure("Treeview", background=surface, fieldbackground=surface, foreground=fg,
                    bordercolor=border, rowheight=28)
    style.configure("Treeview.Heading", background=raised, foreground=muted, lightcolor=raised,
                    darkcolor=raised, bordercolor=border, padding=(8, 6), font=(FONT, 9, "bold"))
    style.map("Treeview", background=[("selected", colors["selected"])], foreground=[("selected", fg)])
    style.configure("Vertical.TScrollbar", background=colors["scroll"], troughcolor=raised, bordercolor=border,
                    lightcolor=colors["scroll"], darkcolor=colors["scroll"], arrowcolor=fg, width=15)
    style.map("Vertical.TScrollbar", background=[("active", colors["scroll_hover"]), ("pressed", accent)])
    style.configure("Forge.Horizontal.TProgressbar", background=accent, troughcolor=raised,
                    lightcolor=accent, darkcolor=accent, bordercolor=border)

    focus = dict(bordercolor=[("focus", accent)], lightcolor=[("focus", accent)], darkcolor=[("focus", accent)])
    style.configure("TEntry", fieldbackground=surface, foreground=fg, padding=6, insertcolor=fg,
                    bordercolor=border, lightcolor=surface, darkcolor=surface)
    style.map("TEntry", fieldbackground=[("disabled", bg), ("readonly", bg)],
              foreground=[("disabled", disabled)], **focus)
    style.configure("TCombobox", fieldbackground=surface, foreground=fg, padding=6, background=surface,
                    arrowcolor=fg, bordercolor=border, lightcolor=surface, darkcolor=surface,
                    selectbackground=surface, selectforeground=fg)
    style.map("TCombobox", fieldbackground=[("disabled", bg), ("readonly", surface)],
              foreground=[("disabled", disabled), ("readonly", fg)], selectbackground=[("readonly", surface)],
              selectforeground=[("readonly", fg)], arrowcolor=[("disabled", disabled)], **focus)
    style.configure("TCheckbutton", background=bg, foreground=fg, indicatorbackground=surface,
                    indicatorforeground=fg, focuscolor=accent, padding=(3, 3))
    style.map("TCheckbutton", background=[("active", bg)], foreground=[("disabled", disabled)],
              indicatorbackground=[("disabled", bg), ("selected", colors["check"])],
              indicatorforeground=[("selected", "#FFFFFF")])

    # Aufklappliste der Auswahlfelder und klassische Textfelder
    for option, value in (("background", surface), ("foreground", fg), ("selectBackground", colors["selected"]),
                          ("selectForeground", fg), ("borderWidth", 0)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
    root.option_add("*Text.background", surface)
    root.option_add("*Text.foreground", fg)
    root.option_add("*Text.insertBackground", fg)
    return colors


def style_text(widget, colors, console=False):
    """Klassisches Tk-Textfeld passend einfärben (ttk-Stile greifen dort nicht)."""
    widget.configure(background=colors["console" if console else "surface"],
                     foreground=colors["muted" if console else "foreground"],
                     insertbackground=colors["foreground"], selectbackground=colors["text_selection"],
                     selectforeground=colors["foreground"], borderwidth=0, highlightthickness=1,
                     highlightbackground=colors["border"], highlightcolor=colors["accent"], padx=10, pady=8)


def _colorref(hex_color):
    """"#RRGGBB" als Windows-Farbwert (0x00BBGGRR)."""
    text = hex_color.lstrip("#")
    red, green, blue = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    return red | (green << 8) | (blue << 16)


def style_titlebar(window, colors):
    """Windows-11-Titelleiste in Fensterfarbe; auf anderen Systemen passiert nichts."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import byref, c_int, sizeof

        window.update_idletasks()
        handle = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        light = colors["background"] == LIGHT["background"]
        for attribute, value in ((20, 0 if light else 1), (35, _colorref(colors["background"])),
                                 (36, _colorref(colors["muted" if light else "foreground"])),
                                 (34, _colorref(colors["border"]))):
            number = c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(handle), attribute, byref(number), sizeof(number))
    except Exception:  # noqa: BLE001 - reine Optik: nie ein Fenster verhindern
        pass
