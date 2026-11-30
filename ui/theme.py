"""Charte visuelle : palette (clair / sombre), typographie, animations CSS.

Le CSS est injecté une seule fois par exécution de page. Toutes les animations sont désactivées
lorsque l'utilisateur demande `prefers-reduced-motion`.
"""

from __future__ import annotations

import streamlit as st

LIGHT = {
    "bg": "#FAFAF7",
    "card": "#FFFFFF",
    "border": "#E7E5E0",
    "ink": "#1F2A44",
    "muted": "#5F6573",
    "accent": "#7A2E3A",
    "accent-soft": "#F4E9EB",
    "ok": "#5B8C6B",
    "ok-text": "#3E6B4C",
    "ok-soft": "#E8F0EA",
    "warn": "#C08A2E",
    "warn-text": "#82590F",
    "warn-soft": "#F7EEDC",
    "danger": "#B23B3B",
    "danger-text": "#9E2F2F",
    "danger-soft": "#F6E3E3",
    "neutral": "#8A8F99",
    "neutral-soft": "#EEEDE9",
    "shadow": "0 1px 2px rgba(31,42,68,.04), 0 6px 20px rgba(31,42,68,.05)",
    "shadow-hover": "0 2px 4px rgba(31,42,68,.06), 0 10px 28px rgba(31,42,68,.09)",
}

# Palette sombre dérivée ; contrastes du texte ≥ 4,5:1 sur les fonds de carte (WCAG AA).
DARK = {
    "bg": "#14171F",
    "card": "#1C2130",
    "border": "#2C3344",
    "ink": "#E6E4DF",
    "muted": "#A7A9B0",
    "accent": "#D98C99",
    "accent-soft": "#3A2329",
    "ok": "#7FB08E",
    "ok-text": "#9CC7A9",
    "ok-soft": "#1F3328",
    "warn": "#D9A54A",
    "warn-text": "#E5BC6E",
    "warn-soft": "#3A2F1A",
    "danger": "#E06C6C",
    "danger-text": "#EE9090",
    "danger-soft": "#3D2022",
    "neutral": "#8A8F99",
    "neutral-soft": "#262B38",
    "shadow": "0 1px 2px rgba(0,0,0,.25), 0 6px 20px rgba(0,0,0,.25)",
    "shadow-hover": "0 2px 4px rgba(0,0,0,.3), 0 10px 28px rgba(0,0,0,.35)",
}


def _palette() -> dict[str, str]:
    try:
        theme_type = st.context.theme.type  # "light" | "dark"
    except Exception:  # pragma: no cover - versions anciennes
        theme_type = "light"
    return DARK if theme_type == "dark" else LIGHT


_CSS = """
:root { %(vars)s }

/* --- Typographie --------------------------------------------------------- */
.fx-serif, h1, h2, h3 { font-family: 'Source Serif 4', Georgia, serif !important; letter-spacing: -.01em; }
.fx-num { font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }
.block-container { padding-top: 2.2rem; max-width: 1240px; }

/* --- Cartes -------------------------------------------------------------- */
.fx-card {
  background: var(--fx-card); border: 1px solid var(--fx-border); border-radius: 12px;
  box-shadow: var(--fx-shadow); padding: 1.15rem 1.3rem; margin-bottom: .9rem;
  transition: transform 150ms ease, box-shadow 150ms ease;
  animation: fx-rise 240ms cubic-bezier(.2,.8,.2,1) both; animation-delay: calc(var(--i, 0) * 40ms);
}
.fx-card:hover { transform: translateY(-2px); box-shadow: var(--fx-shadow-hover); }
.fx-card.fx-accent { border-left: 3px solid var(--fx-accent); }
.fx-kpi-label { color: var(--fx-muted); font-size: .82rem; text-transform: uppercase; letter-spacing: .06em; }
.fx-kpi-value { color: var(--fx-ink); font-size: 2rem; font-weight: 600; line-height: 1.15; margin-top: .25rem; }
.fx-kpi-sub { color: var(--fx-muted); font-size: .85rem; margin-top: .2rem; }
.fx-muted { color: var(--fx-muted); }
.fx-small { font-size: .85rem; }
@keyframes fx-rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }

/* --- Badges -------------------------------------------------------------- */
.fx-badge { display: inline-block; padding: .12rem .55rem; border-radius: 999px; font-size: .76rem;
  font-weight: 500; line-height: 1.5; white-space: nowrap; vertical-align: middle; }
.fx-badge.ok { background: var(--fx-ok-soft); color: var(--fx-ok-text); }
.fx-badge.warn { background: var(--fx-warn-soft); color: var(--fx-warn-text); }
.fx-badge.danger { background: var(--fx-danger-soft); color: var(--fx-danger-text); }
.fx-badge.neutral { background: var(--fx-neutral-soft); color: var(--fx-muted); }
.fx-badge.accent { background: var(--fx-accent-soft); color: var(--fx-accent); }
.fx-badge.outline { border: 1px dashed var(--fx-warn); color: var(--fx-warn-text); background: transparent; }

/* --- Échéance principale et compte à rebours ----------------------------- */
.fx-next { display: flex; align-items: center; gap: 1.4rem; }
.fx-ring { width: 92px; height: 92px; flex: none; }
.fx-ring circle { fill: none; stroke-width: 7; }
.fx-ring .track { stroke: var(--fx-neutral-soft); }
.fx-ring .bar { stroke-linecap: round; transform: rotate(-90deg); transform-origin: 50%% 50%%;
  animation: fx-fill 600ms cubic-bezier(.2,.8,.2,1) both; }
.fx-ring text { fill: var(--fx-ink); font-weight: 600; font-size: 19px; font-family: Inter, sans-serif; }
@keyframes fx-fill { from { stroke-dashoffset: var(--fx-circ); } }
.fx-next-title { font-family: 'Source Serif 4', Georgia, serif; font-size: 1.3rem; color: var(--fx-ink); }
.fx-next-date { font-size: 1.05rem; color: var(--fx-ink); margin-top: .2rem; }

/* --- Stepper ------------------------------------------------------------- */
.fx-stepper { display: flex; gap: .25rem; overflow-x: auto; padding: .4rem 0 .2rem; }
.fx-step { flex: 1 0 86px; text-align: center; font-size: .74rem; color: var(--fx-muted); position: relative;
  padding-top: 1.1rem; }
.fx-step::before { content: ""; position: absolute; top: .38rem; left: 0; right: 0; height: 2px;
  background: var(--fx-border); }
.fx-step .dot { position: absolute; top: 0; left: 50%%; width: 12px; height: 12px; margin-left: -6px;
  border-radius: 50%%; background: var(--fx-card); border: 2px solid var(--fx-border); z-index: 1; }
.fx-step.done { color: var(--fx-ink); }
.fx-step.done .dot { background: var(--fx-ink); border-color: var(--fx-ink); }
.fx-step.done::before { background: var(--fx-ink); }
.fx-step.current { color: var(--fx-accent); font-weight: 600; }
.fx-step.current .dot { border-color: var(--fx-accent); background: var(--fx-accent); }
.fx-step.current::after { content: ""; position: absolute; left: 20%%; right: 20%%; bottom: -6px; height: 2px;
  background: var(--fx-accent); transform-origin: left; animation: fx-slide 400ms cubic-bezier(.2,.8,.2,1) both; }
@keyframes fx-slide { from { transform: scaleX(0); } to { transform: scaleX(1); } }

/* --- Chronologie --------------------------------------------------------- */
.fx-timeline { border-left: 2px solid var(--fx-border); margin-left: .45rem; padding-left: 1.2rem; }
.fx-tl-item { position: relative; padding: .1rem 0 1rem; animation: fx-rise 240ms cubic-bezier(.2,.8,.2,1) both;
  animation-delay: calc(var(--i, 0) * 40ms); }
.fx-tl-item::before { content: ""; position: absolute; left: -1.62rem; top: .4rem; width: 10px; height: 10px;
  border-radius: 50%%; background: var(--fx-card); border: 2px solid var(--fx-ink); }
.fx-tl-item.auto::before { border-color: var(--fx-neutral); }
.fx-tl-date { color: var(--fx-muted); font-size: .8rem; }
.fx-tl-title { color: var(--fx-ink); font-weight: 500; }

/* --- Lignes d'échéance --------------------------------------------------- */
.fx-row { display: flex; align-items: center; gap: .9rem; padding: .65rem .2rem; border-bottom: 1px solid var(--fx-border);
  transition: transform 150ms ease, background 150ms ease; }
.fx-row:hover { transform: translateY(-1px); background: var(--fx-neutral-soft); }
.fx-row:last-child { border-bottom: none; }
.fx-row .when { width: 108px; flex: none; font-variant-numeric: tabular-nums; color: var(--fx-ink); font-weight: 500; }
.fx-row .what { flex: 1; min-width: 0; }
.fx-row .what .t { color: var(--fx-ink); }
.fx-row .what .s { color: var(--fx-muted); font-size: .8rem; }
.fx-row .what .b:not(:empty) { margin-top: .3rem; display: flex; gap: .35rem; flex-wrap: wrap; }
.fx-bar { width: 4px; align-self: stretch; border-radius: 2px; flex: none; }
.fx-bar.danger { background: var(--fx-danger); } .fx-bar.warn { background: var(--fx-warn); }
.fx-bar.ok { background: var(--fx-ok); } .fx-bar.neutral { background: var(--fx-neutral); }

/* --- Fil d'Ariane, pied de page, squelettes ------------------------------ */
.fx-crumb { color: var(--fx-muted); font-size: .8rem; letter-spacing: .02em; margin-bottom: .1rem; }
.fx-crumb b { color: var(--fx-ink); font-weight: 500; }
.fx-footer { margin-top: 3rem; padding-top: .9rem; border-top: 1px solid var(--fx-border); color: var(--fx-muted);
  font-size: .78rem; }
.fx-skeleton { height: 14px; border-radius: 6px; background: linear-gradient(90deg, var(--fx-neutral-soft) 25%%,
  var(--fx-border) 50%%, var(--fx-neutral-soft) 75%%); background-size: 200%% 100%%;
  animation: fx-shimmer 1.2s linear infinite; }
@keyframes fx-shimmer { from { background-position: 200%% 0; } to { background-position: -200%% 0; } }
.fx-empty { color: var(--fx-muted); padding: 1rem 0; }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
"""


def inject_theme() -> None:
    """Injecte la charte (variables CSS selon le thème clair ou sombre actif)."""
    palette = _palette()
    css_vars = " ".join(f"--fx-{k}: {v};" for k, v in palette.items())
    st.html(f"<style>{_CSS % {'vars': css_vars}}</style>")


def palette() -> dict[str, str]:
    return _palette()
