"""compat.py - keeps the app working across Streamlit versions (1.37 and newer)."""
import inspect

import streamlit as st
import streamlit.components.v1 as components


def _wants_width_api():
    try:
        for fn in (st.button, st.dataframe):
            if "width" not in inspect.signature(fn).parameters:
                return False
        return True
    except Exception:
        return False


# Use  **S  wherever a widget should fill its column.
S = {"width": "stretch"} if _wants_width_api() else {"use_container_width": True}


def html_frame(html, height):
    """Show a self-contained HTML page (the maps) inside the app."""
    if hasattr(st, "iframe"):
        st.iframe(html, height=height)
    else:
        components.html(html, height=height)
