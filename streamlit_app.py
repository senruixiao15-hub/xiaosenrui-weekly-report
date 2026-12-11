"""Serve the complete, editable weekly archive without sharing readers' edits."""
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="xiaosenrui-weekly report", layout="wide")
page = Path(__file__).with_name("weekly-report.html").read_text(encoding="utf-8")
# The embedded board has no separate web server for its historical attachments.
from html.parser import HTMLParser
class Attachments(HTMLParser):
    def handle_starttag(self, tag, attrs):
        global page
        attrs = dict(attrs)
        if tag == "a" and attrs.get("data-backup") and attrs.get("href", "").startswith("archive/"):
            old = 'href="' + attrs["href"] + '"'
            new = 'download="历史周报.html" href="data:text/html;charset=utf-8;base64,' + attrs["data-backup"] + '"'
            page = page.replace(old, new)
Attachments().feed(page)
components.html(page, height=900, scrolling=True)
