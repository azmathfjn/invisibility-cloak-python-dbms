import streamlit as st
import cv2
import numpy as np
import time
import os
from PIL import Image

from database import (
    create_tables, register_user, login_user,
    update_theme, update_last_color,
    start_session, end_session,
    get_user_sessions, get_invisibility_score,
    get_color_stats, get_total_sessions, get_total_time,
)

# ─────────────────────────────────────────────────────────────────
# CLOAK FUNCTIONS
# ─────────────────────────────────────────────────────────────────
def hex_to_hsv_range(hex_color):
    hex_color = hex_color.lstrip('#')
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    bgr = np.uint8([[[b, g, r]]])
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[0][0]
    h, s = int(hsv[0]), int(hsv[1])

    # Warn if white/light
    if s < 50:
        return (np.array([0,   0,   220]),
                np.array([180, 30,  255]),
                None, None)

    h_range = 15
    # Red wraps around HSV 0/180
    if h < 15 or h > 165:
        return (np.array([0,   120, 70]),
                np.array([10,  255, 255]),
                np.array([170, 120, 70]),
                np.array([180, 255, 255]))

    lower1 = np.array([max(h - h_range, 0),   80,  60])
    upper1 = np.array([min(h + h_range, 179), 255, 255])
    return lower1, upper1, None, None


def create_mask(frame, lower1, upper1, lower2=None, upper2=None):
    hsv  = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, lower1, upper1)
    if lower2 is not None and upper2 is not None:
        mask = cv2.bitwise_or(mask, cv2.inRange(hsv, lower2, upper2))
    kernel = np.ones((5, 5), np.uint8)
    mask   = cv2.morphologyEx(mask, cv2.MORPH_OPEN,   kernel, iterations=2)
    mask   = cv2.morphologyEx(mask, cv2.MORPH_DILATE, kernel, iterations=1)
    return mask


def apply_cloak(frame, background, mask):
    bg       = cv2.resize(background, (frame.shape[1], frame.shape[0]))
    mask_inv = cv2.bitwise_not(mask)
    return cv2.add(
        cv2.bitwise_and(bg,    bg,    mask=mask),
        cv2.bitwise_and(frame, frame, mask=mask_inv)
    )


# ─────────────────────────────────────────────────────────────────
# INIT
# ─────────────────────────────────────────────────────────────────
create_tables()

st.set_page_config(
    page_title="🧙 Harry Potter Invisibility Cloak",
    page_icon="🧙", layout="wide",
    initial_sidebar_state="expanded"
)

defaults = {
    "logged_in":        False,
    "user":             None,
    "page":             "🏠 Home",
    "cloak_running":    False,
    "session_id":       None,
    "session_start":    None,
    "background_frame": None,
    "bg_bytes":         None,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

HOUSE_COLORS = {
    "Gryffindor":"#AE0001","Slytherin":"#1A472A",
    "Hufflepuff":"#F0C75E","Ravenclaw":"#0E1A40",
}

# ─────────────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────────────
def get_css(t="dark"):
    g       = "#f5c518"                      if t=="dark" else "#8B0000"
    bg      = "#0d0d1a"                      if t=="dark" else "#fdf8f0"
    bgg     = "linear-gradient(135deg,#0d0d1a,#1a1a2e,#16213e)" \
              if t=="dark" else "linear-gradient(135deg,#fdf8f0,#f5ece0,#ede3d5)"
    tc      = "#e8d5b7"                      if t=="dark" else "#2c1810"
    sub     = "#9b8ea0"                      if t=="dark" else "#7a6a5a"
    cbg     = "rgba(255,255,255,.05)"        if t=="dark" else "rgba(0,0,0,.04)"
    cbdr    = "rgba(245,197,24,.2)"          if t=="dark" else "rgba(139,0,0,.2)"
    sbg     = "rgba(245,197,24,.08)"         if t=="dark" else "rgba(139,0,0,.06)"
    sbdr    = "rgba(245,197,24,.3)"          if t=="dark" else "rgba(139,0,0,.25)"
    btnbg   = "linear-gradient(135deg,#f5c518,#c8a951)" \
              if t=="dark" else "linear-gradient(135deg,#8B0000,#c0392b)"
    btnc    = "#0d0d1a"                      if t=="dark" else "white"
    return f"""<style>
    @import url('https://fonts.googleapis.com/css2?family=Cinzel:wght@400;700&family=Lato&display=swap');
    html,body,[class*="css"]{{background:{bg}!important;color:{tc}!important;font-family:'Lato',sans-serif;}}
    .stApp{{background:{bgg}!important;}}
    .main-title{{font-family:'Cinzel',serif;font-size:2.6rem;text-align:center;
        background:linear-gradient(90deg,{g},{g});
        -webkit-background-clip:text;-webkit-text-fill-color:transparent;margin-bottom:.2rem;}}
    .sub-title{{text-align:center;color:{sub};font-size:1rem;font-style:italic;margin-bottom:1.5rem;}}
    .card{{background:{cbg};border:1px solid {cbdr};border-radius:12px;padding:1.5rem;margin:.5rem 0;}}
    .stat-box{{background:{sbg};border:1px solid {sbdr};border-radius:10px;padding:1rem;text-align:center;}}
    .stat-number{{font-family:'Cinzel',serif;font-size:2rem;color:{g};}}
    .stat-label{{font-size:.8rem;color:{sub};}}
    div[data-testid="stButton"] button{{
        background:{btnbg};color:{btnc};border:none;border-radius:8px;font-weight:bold;}}
    </style>"""

def theme():
    return st.session_state.user.get("theme","dark") if st.session_state.user else "dark"

# ─────────────────────────────────────────────────────────────────
# LOGIN
# ─────────────────────────────────────────────────────────────────
def page_login():
    st.markdown(get_css("dark"), unsafe_allow_html=True)
    st.markdown('<div class="main-title">⚡ Harry Potter\'s Invisibility Cloak</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">✨ Enter the magical world of invisibility ✨</div>', unsafe_allow_html=True)
    _, col, _ = st.columns([1,2,1])
    with col:
        t1, t2 = st.tabs(["🔐 Login","✨ Register"])
        with t1:
            st.markdown("#### Welcome back, wizard!")
            uname = st.text_input("Username", key="lu", placeholder="Your wizard name")
            pwd   = st.text_input("Password", type="password", key="lp")
            st.write("")
            if st.button("🧙 Enter the Magical World", use_container_width=True, key="btn_login"):
                if not uname.strip() or not pwd.strip():
                    st.error("Fill in both fields!")
                else:
                    ok, user = login_user(uname.strip(), pwd.strip())
                    if ok:
                        st.session_state.logged_in = True
                        st.session_state.user      = user
                        st.session_state.page      = "🏠 Home"
                        st.rerun()
                    else:
                        st.error("❌ Wrong username or password!")
        with t2:
            st.markdown("#### Create your wizard profile!")
            nu  = st.text_input("Username",         key="ru")
            np_ = st.text_input("Password",         key="rp", type="password")
            nc  = st.text_input("Confirm Password", key="rc", type="password")
            house = st.selectbox("Hogwarts House 🏰",
                                 ["Gryffindor","Slytherin","Hufflepuff","Ravenclaw"])
            st.info({"Gryffindor":"🦁 Brave!","Slytherin":"🐍 Cunning!",
                     "Hufflepuff":"🦡 Loyal!","Ravenclaw":"🦅 Wise!"}[house])
            if st.button("✨ Join Hogwarts!", use_container_width=True, key="btn_reg"):
                if not nu.strip() or not np_.strip() or not nc.strip():
                    st.error("Fill all fields!")
                elif len(np_) < 6:
                    st.error("Password must be 6+ characters!")
                elif np_ != nc:
                    st.error("Passwords don't match!")
                else:
                    ok, msg = register_user(nu.strip(), np_.strip(), house)
                    st.success(f"✅ Welcome, {nu}! Now login.") if ok else st.error(f"❌ {msg}")

# ─────────────────────────────────────────────────────────────────
# SIDEBAR  — Backgrounds nav removed
# ─────────────────────────────────────────────────────────────────
def sidebar():
    user  = st.session_state.user
    t     = theme()
    house = user.get("house","Gryffindor")
    g     = "#f5c518" if t=="dark" else "#8B0000"
    with st.sidebar:
        st.markdown(f"""
        <div style="text-align:center;padding:1rem 0;">
          <div style="font-size:3rem;">🧙‍♂️</div>
          <div style="font-family:'Cinzel',serif;font-size:1.2rem;color:{g};">{user['username']}</div>
          <div style="background:{HOUSE_COLORS.get(house,'#AE0001')};color:white;
               border-radius:20px;padding:3px 12px;font-size:.8rem;
               display:inline-block;margin-top:4px;">{house}</div>
        </div><hr style="border-color:rgba(255,255,255,.1);">
        """, unsafe_allow_html=True)

        # Theme toggle
        st.markdown("**🎨 Theme**")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🌙 Dark",  use_container_width=True, key="s_dark"):
                st.session_state.user["theme"] = "dark"
                update_theme(user["id"], "dark"); st.rerun()
        with c2:
            if st.button("☀️ Light", use_container_width=True, key="s_light"):
                st.session_state.user["theme"] = "light"
                update_theme(user["id"], "light"); st.rerun()

        st.markdown("<hr style='border-color:rgba(255,255,255,.1);'>", unsafe_allow_html=True)

        # Navigation — only 3 pages now (Backgrounds removed)
        st.markdown("**📚 Navigation**")
        for p in ["🏠 Home", "🎥 Cloak Room", "📊 Dashboard"]:
            if st.button(p, use_container_width=True, key=f"nav_{p}"):
                st.session_state.page = p
                st.rerun()

        st.markdown("<hr style='border-color:rgba(255,255,255,.1);'>", unsafe_allow_html=True)

        # Score
        score = get_invisibility_score(user["id"])
        st.markdown(f"""
        <div style="text-align:center;">
          <div style="font-size:.8rem;color:#9b8ea0;">🏆 Invisibility Score</div>
          <div style="font-family:'Cinzel',serif;font-size:1.8rem;color:{g};">{score}</div>
        </div>""", unsafe_allow_html=True)
        st.write("")

        if st.button("🚪 Logout", use_container_width=True, key="s_logout"):
            for k, v in defaults.items(): st.session_state[k] = v
            st.rerun()

# ─────────────────────────────────────────────────────────────────
# HOME
# ─────────────────────────────────────────────────────────────────
def page_home():
    user = st.session_state.user
    t    = theme()
    st.markdown(get_css(t), unsafe_allow_html=True)
    st.markdown('<div class="main-title">⚡ Harry Potter\'s Invisibility Cloak</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">✨ The magic is in your hands ✨</div>', unsafe_allow_html=True)

    ts  = get_total_sessions(user["id"])
    tt  = get_total_time(user["id"])
    sc  = get_invisibility_score(user["id"])
    cs  = get_color_stats(user["id"])
    fav = cs[0]["color"] if cs else "None yet"

    for col, num, lbl in zip(
        st.columns(4),
        [ts, f"{tt}s", sc, fav],
        ["Sessions","Total Time","Score","Fav Color"]
    ):
        with col:
            st.markdown(f'<div class="stat-box"><div class="stat-number">{num}</div>'
                        f'<div class="stat-label">{lbl}</div></div>', unsafe_allow_html=True)

    st.write("")
    ca, cb = st.columns(2)
    with ca:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown("### 🗺️ How to use")
        st.markdown("""
1. **🎥 Cloak Room** — pick a color from the palette
2. Step OUT of camera frame → take background snapshot
3. Click **Activate Cloak** → camera opens live
4. Wear your colored cloth → it disappears! ✨
5. **📊 Dashboard** — view your session history & stats

💡 **Best colors to use:** Red 🔴, Blue 🔵, Green 🟢
        """)
        st.markdown('</div>', unsafe_allow_html=True)
    with cb:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown("### 🏰 Your Hogwarts House")
        house = user.get("house","Gryffindor")
        st.info({"Gryffindor":"🦁 Brave and daring! Your cloak shines in scarlet.",
                 "Slytherin": "🐍 Cunning! Your cloak glimmers in green.",
                 "Hufflepuff":"🦡 Loyal! Your cloak glows in yellow.",
                 "Ravenclaw": "🦅 Wise! Your cloak shimmers in blue."}.get(house,""))
        st.markdown('</div>', unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────────
# CLOAK ROOM — Presets removed, Background selector removed
# ─────────────────────────────────────────────────────────────────
def page_cloak_room():
    user = st.session_state.user
    t    = theme()
    st.markdown(get_css(t), unsafe_allow_html=True)
    st.markdown('<div class="main-title">🎥 Cloak Room</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">Choose your color and become invisible!</div>', unsafe_allow_html=True)

    col_ctrl, col_cam = st.columns([1, 2])

    with col_ctrl:
        st.markdown("### ⚙️ Settings")

        # ── Color picker ONLY (no presets) ──────────────────────
        st.markdown("**🎨 Step 0 — Pick Cloak Color**")
        st.info("💡 Best: Red 🔴, Blue 🔵, Green 🟢 — avoid white/light colors")

        last_color  = user.get("last_color") or "#FF0000"
        cloak_color = st.color_picker(
            "Choose the color you want to make invisible:",
            value=last_color,
            key="color_pick"
        )

        # Show selected color preview box
        st.markdown(f"""
        <div style="background:{cloak_color};border-radius:8px;padding:10px;
             text-align:center;color:white;font-weight:bold;
             border:2px solid rgba(255,255,255,0.3);margin-top:6px;
             text-shadow:0 1px 3px rgba(0,0,0,0.8);">
            ✅ Selected Color: {cloak_color}
        </div>""", unsafe_allow_html=True)

        st.markdown("---")

        # ── STEP 1: Capture Background ──────────────────────────
        st.markdown("**Step 1 — Capture Background**")
        st.info("Step OUT of the camera frame completely, then click Take Photo.")

        bg_snap = st.camera_input("📸 Take background snapshot", key="bgcam")
        if bg_snap is not None:
            arr = np.frombuffer(bg_snap.getvalue(), np.uint8)
            st.session_state.background_frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            st.session_state.bg_bytes         = bg_snap.getvalue()
            st.success("✅ Background captured! Now activate the cloak.")

        if st.session_state.bg_bytes:
            st.image(st.session_state.bg_bytes,
                     caption="Captured Background", use_container_width=True)

        st.markdown("---")

        # ── STEP 2: Activate / Deactivate ──────────────────────
        st.markdown("**Step 2 — Activate Cloak**")
        if not st.session_state.cloak_running:
            if st.button("🧙 Activate Cloak!", use_container_width=True, key="btn_act"):
                if st.session_state.background_frame is None:
                    st.error("First capture the background above!")
                else:
                    update_last_color(user["id"], cloak_color)
                    sid = start_session(user["id"], cloak_color, "captured")
                    st.session_state.session_id    = sid
                    st.session_state.session_start = time.time()
                    st.session_state.cloak_running = True
                    st.rerun()
        else:
            if st.button("🛑 Deactivate Cloak", use_container_width=True, key="btn_deact"):
                if st.session_state.session_id:
                    end_session(st.session_state.session_id)
                st.session_state.cloak_running = False
                st.session_state.session_id    = None
                st.session_state.session_start = None
                st.success("Cloak deactivated! Session saved ✅")
                st.rerun()

    # ── RIGHT: Live Camera ───────────────────────────────────────
    with col_cam:
        st.markdown("### 📹 Live Camera Feed")

        if not st.session_state.cloak_running:
            st.markdown("""
            <div class="card" style="text-align:center;padding:4rem;">
                <div style="font-size:4rem;">🧙</div>
                <div style="margin-top:1rem;color:#9b8ea0;">
                    Follow the steps on the left<br>to activate the cloak!
                </div>
            </div>""", unsafe_allow_html=True)

        elif st.session_state.background_frame is None:
            st.warning("⚠️ Please capture the background first!")

        else:
            st.success(f"🧙 Cloak LIVE! Color: {cloak_color} — Wear matching cloth, it disappears! ✨")

            background               = st.session_state.background_frame.copy()
            lower1, upper1, lower2, upper2 = hex_to_hsv_range(cloak_color)

            timer_box    = st.empty()
            frame_window = st.empty()
            stop_btn     = st.button("⏹ Stop Live Feed", key="stop_feed", use_container_width=True)

            cap = cv2.VideoCapture(0)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            if not cap.isOpened():
                st.error("❌ Cannot open webcam! Check your camera.")
            else:
                count = 0
                while True:
                    ret, frame = cap.read()
                    if not ret:
                        st.error("❌ Webcam disconnected!")
                        break

                    frame = cv2.flip(frame, 1)
                    bg    = cv2.resize(background, (frame.shape[1], frame.shape[0]))
                    mask  = create_mask(frame, lower1, upper1, lower2, upper2)
                    out   = apply_cloak(frame, bg, mask)

                    # Show live cloaked video
                    frame_window.image(
                        cv2.cvtColor(out, cv2.COLOR_BGR2RGB),
                        channels="RGB", use_container_width=True
                    )

                    # Live timer
                    elapsed    = int(time.time() - st.session_state.session_start)
                    mins, secs = divmod(elapsed, 60)
                    timer_box.markdown(
                        f'<div class="stat-box" style="margin-bottom:8px;">'
                        f'<div class="stat-number">⏱️ {mins:02d}:{secs:02d}</div>'
                        f'<div class="stat-label">Cloak Active</div></div>',
                        unsafe_allow_html=True
                    )

                    count += 1
                    if stop_btn or count >= 10000:
                        break

                cap.release()
                if count >= 10000:
                    st.info("🔄 Feed paused. Click Activate Cloak to resume!")

# ─────────────────────────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────────────────────────
def page_dashboard():
    user = st.session_state.user
    t    = theme()
    st.markdown(get_css(t), unsafe_allow_html=True)
    st.markdown('<div class="main-title">📊 Dashboard</div>', unsafe_allow_html=True)
    st.markdown('<div class="sub-title">Your invisibility stats & session history</div>', unsafe_allow_html=True)

    ts = get_total_sessions(user["id"])
    tt = get_total_time(user["id"])
    sc = get_invisibility_score(user["id"])
    cs = get_color_stats(user["id"])

    for col, num, lbl in zip(
        st.columns(3),
        [ts, f"{tt}s", sc],
        ["🎯 Total Sessions","⏱️ Total Time","🏆 Invisibility Score"]
    ):
        with col:
            st.markdown(f'<div class="stat-box"><div class="stat-number">{num}</div>'
                        f'<div class="stat-label">{lbl}</div></div>', unsafe_allow_html=True)

    st.write("")

    if cs:
        st.markdown("### 🎨 Color Usage Chart")
        st.bar_chart({s["color"]: s["count"] for s in cs if s["color"]})
    else:
        st.info("No color data yet — use the Cloak Room first!")

    st.markdown("---")
    st.markdown("### 📋 Session History")
    sessions = get_user_sessions(user["id"])
    if not sessions:
        st.info("No sessions yet — activate the cloak to start!")
    else:
        import pandas as pd
        df   = pd.DataFrame(sessions)
        keep = [c for c in ["id","start_time","end_time",
                             "duration_seconds","cloak_color","background_used"]
                if c in df.columns]
        df   = df[keep]
        df.columns = ["ID","Start","End","Duration(s)","Color","Background"][:len(keep)]
        st.dataframe(df, use_container_width=True)

# ─────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────
def main():
    if not st.session_state.logged_in:
        page_login()
        return

    sidebar()
    p = st.session_state.page

    if   p == "🏠 Home":       page_home()
    elif p == "🎥 Cloak Room": page_cloak_room()
    elif p == "📊 Dashboard":  page_dashboard()

if __name__ == "__main__":
    main()