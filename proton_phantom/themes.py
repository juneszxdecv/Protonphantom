from __future__ import annotations


THEMES = {
    "phantom": "Phantom Coral",
    "navigator": "Navigator Mint",
    "solar": "Solar Amber",
}


def theme_css(theme: str) -> str:
    if theme == "phantom":
        return "\n"
    if theme not in THEMES:
        theme = "phantom"
    palettes = {
        "navigator": {
            "background": "#0b1211", "sidebar": "#080e0d", "card": "#111c1a",
            "border": "#263a35", "accent": "#62dfc0", "accent_hover": "#7ce9cf",
            "accent_text": "#081511", "active": "#16302a", "badge": "#19362f",
        },
        "solar": {
            "background": "#14110c", "sidebar": "#0e0c09", "card": "#1d1912",
            "border": "#3c3325", "accent": "#f0b35e", "accent_hover": "#ffc779",
            "accent_text": "#1b1308", "active": "#352a19", "badge": "#382d1a",
        },
    }
    colors = palettes[theme]
    return f"""
window, .background, .page {{ background: {colors['background']}; }}
.sidebar {{ background: {colors['sidebar']}; border-color: {colors['border']}; }}
.card, .stat-card, .diagnostic-card, .backup-card, .form-card, .list-row, .game-card {{
    background: {colors['card']}; border-color: {colors['border']};
}}
.primary-button {{ background: {colors['accent']}; color: {colors['accent_text']}; }}
.primary-button:hover {{ background: {colors['accent_hover']}; }}
.nav-button.active {{ background: {colors['active']}; color: {colors['accent']}; }}
.nav-button.active image, .accent, .stat-icon {{ color: {colors['accent']}; }}
.switch:checked, switch:checked {{ background: {colors['accent']}; }}
.badge {{ background: {colors['badge']}; color: {colors['accent']}; }}
.entry:focus, entry:focus {{ border-color: {colors['accent']}; }}
.stat-icon {{ background: {colors['active']}; }}
"""
