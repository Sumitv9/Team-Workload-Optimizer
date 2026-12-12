"""ui.py - shared look and feel: CSS theme, header, KPI cards, charts/table helpers, flash messages."""
import html

import streamlit as st

import config

CSS = """
<style>
html, body, [class*="css"] { font-family: 'Inter','Segoe UI',system-ui,sans-serif; }
.stApp { background:#F4F6FB; }
.block-container { padding-top:1.4rem; max-width:1320px; }
#MainMenu, footer { visibility:hidden; }
section[data-testid="stSidebar"] { background:#0B1F3A; }
section[data-testid="stSidebar"] * { color:#E2E8F0 !important; }
[data-testid="stSidebarNav"]::before { content:"TeamFlow AI"; display:block; font-size:1.35rem; font-weight:800;
   color:#FFFFFF; padding:1rem 1rem .2rem 1rem; letter-spacing:.3px; }
[data-testid="stSidebarNav"] a { border-radius:8px; margin:2px 8px; }
[data-testid="stSidebarNav"] a[aria-current="page"] { background:#1E3A66; }
.hero { background:linear-gradient(135deg,#0B1F3A 0%,#16345F 100%); color:#fff; padding:1.1rem 1.5rem;
   border-radius:14px; margin-bottom:1.1rem; }
.hero h1 { color:#fff; font-size:1.65rem; font-weight:700; margin:0; padding:0; }
.hero p { color:#B6C4DA; margin:.2rem 0 0 0; font-size:.95rem; }
.kpi { background:#fff; border-radius:12px; padding:.9rem 1.1rem; box-shadow:0 1px 3px rgba(15,23,42,.08);
   margin-bottom:.8rem; }
.kpi-label { color:#64748B; font-size:.78rem; text-transform:uppercase; letter-spacing:.6px; font-weight:600; }
.kpi-value { color:#0B1F3A; font-size:1.8rem; font-weight:800; line-height:1.2; }
.kpi-sub { color:#94A3B8; font-size:.8rem; }
.mcard { background:#fff; border-radius:12px; padding:1rem 1.1rem; box-shadow:0 1px 3px rgba(15,23,42,.08);
   margin-bottom:.8rem; }
.mcard .nm { font-weight:700; color:#0B1F3A; font-size:1.02rem; }
.mcard .rl { color:#64748B; font-size:.82rem; margin-bottom:.5rem; }
.bar { background:#E2E8F0; border-radius:8px; height:10px; overflow:hidden; margin:.35rem 0; }
.bar > div { height:10px; border-radius:8px; }
.badge { display:inline-block; padding:.12rem .6rem; border-radius:999px; color:#fff; font-size:.75rem; font-weight:600; }
.mcard .st { color:#475569; font-size:.82rem; }
.alert { padding:.55rem .9rem; border-radius:8px; margin-bottom:.4rem; font-size:.9rem; border-left:5px solid; background:#fff; }
.alert.critical { border-color:#EF4444; background:#FEF2F2; color:#7F1D1D; }
.alert.warning { border-color:#F59E0B; background:#FFFBEB; color:#78350F; }
.alert.info { border-color:#3B82F6; background:#EFF6FF; color:#1E3A8A; }
h2, h3 { color:#0B1F3A; }
.stButton > button[kind="primary"] { background:#0B1F3A; border:0; }
</style>
"""


def apply_css():
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title, subtitle=""):
    st.markdown(f'<div class="hero"><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div>',
                unsafe_allow_html=True)


def metric_card(label, value, sub="", accent="#2563EB"):
    st.markdown(f'<div class="kpi" style="border-left:5px solid {accent}"><div class="kpi-label">{html.escape(label)}'
                f'</div><div class="kpi-value">{html.escape(str(value))}</div><div class="kpi-sub">{html.escape(sub)}'
                f'</div></div>', unsafe_allow_html=True)


def badge(text, status):
    return f'<span class="badge" style="background:{config.STATUS_COLORS.get(status, "#64748B")}">{html.escape(text)}</span>'


def member_card(r):
    color = config.STATUS_COLORS[r.status]
    pct = 0 if r.workload_pct != r.workload_pct or r.workload_pct is None else r.workload_pct
    width = min(pct, 100)
    pct_txt = "N/A" if r.status == "Unavailable" else f"{pct:.0f}%"
    st.markdown(
        f'<div class="mcard"><div class="nm">{html.escape(r.name)} &nbsp;{badge(r.status, r.status)}</div>'
        f'<div class="rl">{html.escape(r.role)} · {html.escape(r.availability)}</div>'
        f'<div class="bar"><div style="width:{width}%;background:{color}"></div></div>'
        f'<div class="st"><b>{pct_txt}</b> workload · {r.workload_hours} h of {r.capacity:.0f} h capacity · '
        f'{r.available_capacity} h free</div>'
        f'<div class="st">Assigned {r.assigned} · Pending {r.pending} · In progress {r.in_progress} · '
        f'Completed {r.completed}</div></div>', unsafe_allow_html=True)


def show_alerts(alerts, limit=None):
    if not alerts:
        st.success("No alerts - everything looks healthy.")
        return
    icons = {"critical": "🔴", "warning": "🟠", "info": "🔵"}
    for a in alerts[:limit]:
        st.markdown(f'<div class="alert {a["level"]}">{icons[a["level"]]} <b>{html.escape(a["type"])}</b> - '
                    f'{html.escape(a["message"])}</div>', unsafe_allow_html=True)
    if limit and len(alerts) > limit:
        st.caption(f"+ {len(alerts) - limit} more on the Alerts page.")


def style_fig(fig, height=340):
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=50, b=10),
                      font=dict(family="Segoe UI, Inter, sans-serif", color="#0F172A"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      legend=dict(orientation="h", y=-0.2))
    return fig


def show_chart(fig, height=340):
    style_fig(fig, height)
    try:
        st.plotly_chart(fig, width="stretch")
    except Exception:
        st.plotly_chart(fig, use_container_width=True)


def show_df(df, **kwargs):
    try:
        st.dataframe(df, hide_index=True, width="stretch", **kwargs)
    except Exception:
        st.dataframe(df, hide_index=True, use_container_width=True, **kwargs)


def flash(message, kind="success"):
    st.session_state["_flash"] = (kind, message)


def show_flash():
    item = st.session_state.pop("_flash", None)
    if item:
        {"success": st.success, "error": st.error, "warning": st.warning, "info": st.info}[item[0]](item[1])
