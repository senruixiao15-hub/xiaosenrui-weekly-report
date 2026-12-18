"""Serve the existing HTML archive, with progressive enhancements for V2."""
import json
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).parent
st.set_page_config(page_title="肖森芮 Siri · 个人工作周报", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>
.stApp, [data-testid="stAppViewContainer"] {background:#F6F5F1}
[data-testid="stHeader"] {background:transparent; height:0;pointer-events:none}
[data-testid="stToolbar"] {top:0;right:0;opacity:.2;pointer-events:none}
[data-testid="stToolbar"] button,[data-testid="stToolbar"] a {pointer-events:auto}
[data-testid="stToolbar"]:hover {opacity:1}
.stMainBlockContainer {max-width:none!important;padding:0!important}
[data-testid="stVerticalBlock"] {gap:0!important}
[data-testid="stElementContainer"]:has(iframe[data-testid="stIFrame"]),
iframe[data-testid="stIFrame"] {display:block;height:100dvh!important;max-height:100dvh;border:none}
</style>""", unsafe_allow_html=True)
page = (ROOT / "weekly-report.html").read_text(encoding="utf-8")
# A portable export can already contain the UI. Replace only the presentation,
# never the report articles or the saved editorial data.
page = page.split("<!-- weekly-v2:start -->", 1)[0].rsplit("</body>", 1)[0]
if 'id="editorial"' not in page:
    data = (ROOT / "editorial.json").read_text(encoding="utf-8").replace("<", r"\u003c")
    page += f'<script type="application/json" id="editorial">{data}</script>'
ui = (ROOT / "board.html").read_text(encoding="utf-8")
start = json.dumps(str(st.query_params.get("date", ""))).replace("<", r"\u003c")
components.html(page + "<!-- weekly-v2:start -->" + ui.replace("/*start*/''", start) +
                "</body></html>", height=900, scrolling=True)
