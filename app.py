# traffic_system.py
import streamlit as st
import networkx as nx
import pandas as pd
import plotly.graph_objects as go
import random
from datetime import datetime

# -------------------------
# App config & demo creds
# -------------------------
st.set_page_config(page_title="AI Traffic Optimizer", layout="wide")
ADMIN_USER = "admin"
ADMIN_PASS = "123"

st.title("🚦 AI Traffic Optimizer — Admin & User Portal")
st.caption("Prototype: multi-area AI traffic lights + incident reporting + route suggestions")

# -------------------------
# Area graphs definition
# -------------------------
AREAS = {
    "Gurgaon": {
        "nodes": {
            "IFFCO Chowk": (0, 0),
            "MG Road": (1, 0.2),
            "Cyber City": (2, 0),
            "Huda City Centre": (1, -0.8),
            "DLF Phase 3": (0.5, -1),
            "Sector 56": (2.6, 0.3)
        },
        "edges": [
            ("IFFCO Chowk","MG Road"),
            ("MG Road","Cyber City"),
            ("Cyber City","Sector 56"),
            ("MG Road","Huda City Centre"),
            ("Huda City Centre","DLF Phase 3"),
            ("DLF Phase 3","IFFCO Chowk")
        ]
    },
    "Tilak Nagar": {
        "nodes": {
            "Tilak Nagar Plaza": (0,0),
            "Janak Puri West": (1,0.2),
            "Janak Puri East": (2,0),
            "Vikaspuri": (2.6,-0.3),
            "Subhash Nagar": (1,-0.9)
        },
        "edges": [
            ("Tilak Nagar Plaza","Janak Puri West"),
            ("Janak Puri West","Janak Puri East"),
            ("Janak Puri East","Vikaspuri"),
            ("Janak Puri East","Subhash Nagar"),
            ("Subhash Nagar","Tilak Nagar Plaza")
        ]
    },
    "Connaught Place": {
        "nodes": {
            "Rajiv Chowk": (0,0),
            "Barakhamba Road": (1,0.4),
            "Palika Bazaar": (2,0),
            "Janpath": (1,-0.6),
            "Jantar Mantar": (0.2,-1)
        },
        "edges": [
            ("Rajiv Chowk","Barakhamba Road"),
            ("Barakhamba Road","Palika Bazaar"),
            ("Palika Bazaar","Janpath"),
            ("Janpath","Jantar Mantar"),
            ("Jantar Mantar","Rajiv Chowk")
        ]
    },
    "Janakpuri": {
        "nodes": {
            "Janak Puri West": (0,0),
            "Janak Puri East": (1,0),
            "Tilak Nagar": (2,0.2),
            "Vikaspuri": (1,-0.8)
        },
        "edges": [
            ("Janak Puri West","Janak Puri East"),
            ("Janak Puri East","Tilak Nagar"),
            ("Tilak Nagar","Vikaspuri"),
            ("Vikaspuri","Janak Puri West")
        ]
    }
}

# -------------------------
# Session storage init
# -------------------------
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "reports" not in st.session_state:
    st.session_state.reports = []  # list of dicts: {id, area, node, desc, emergency(bool), time, status}
if "signal_overrides" not in st.session_state:
    st.session_state.signal_overrides = {}  # area -> node -> {"status","cycle","by","time"}
if "snapshot" not in st.session_state:
    # snapshot will hold simulated vehicle counts per area per node
    st.session_state.snapshot = {}
if "report_id" not in st.session_state:
    st.session_state.report_id = 1

# initialize snapshot with deterministic-ish values if empty
def init_snapshot():
    for area, info in AREAS.items():
        if area not in st.session_state.snapshot:
            st.session_state.snapshot[area] = {}
            for node in info["nodes"].keys():
                # base stable seed using hash to have repeatable-ish initial values
                base = 40 + (abs(hash(node)) % 60)
                st.session_state.snapshot[area][node] = max(5, base + random.randint(-10, 10))
init_snapshot()

# -------------------------
# AI optimizer functions
# -------------------------
def compute_green_time(vehicles, accident_flag=False, emergency_flag=False):
    """Compute suggested green time (seconds) for a signal.
       - baseline 30s
       - increase with vehicles
       - if emergency present -> priority boost
       - if accident present -> reduce for that node to allow cross movement (heuristic)
    """
    base = 30
    green = base + int(vehicles * 0.3)  # scale factor
    if emergency_flag:
        green += 40  # big priority
    if accident_flag:
        # accident at node: reduce green at that node to allow cross-flow/clear lane (heuristic)
        green = max(10, base - 10)
    return min(180, green)

def suggested_status_from_green(g):
    if g < 40:
        return "green"
    elif g < 80:
        return "yellow"
    else:
        return "red"

# -------------------------
# UI: Role selection + simple routing
# -------------------------
role = st.sidebar.radio("I am a", ["Admin", "User"])

if role == "Admin":
    st.sidebar.subheader("Admin Login")
    username = st.sidebar.text_input("Username")
    password = st.sidebar.text_input("Password", type="password")
    if st.sidebar.button("Login as Admin"):
        if username == ADMIN_USER and password == ADMIN_PASS:
            st.session_state.logged_in = True
            st.sidebar.success("Logged in")
        else:
            st.sidebar.error("Bad credentials")
    if not st.session_state.logged_in:
        st.info("Please login as Admin to access control panel.")
        st.stop()

    # Admin Dashboard
    st.header("🧭 Admin Dashboard — Multi-area control")
    selected_area = st.selectbox("Select area to monitor", list(AREAS.keys()))

    # controls: simulate step / run AI optimizer
    col_sim, col_ai, col_clear = st.columns([1,1,1])
    with col_sim:
        if st.button("Simulate traffic step"):
            # random jitter on current counts
            for node in st.session_state.snapshot[selected_area]:
                jitter = random.randint(-15, 20)
                st.session_state.snapshot[selected_area][node] = max(2, st.session_state.snapshot[selected_area][node] + jitter)
            st.success("Simulated traffic step applied for " + selected_area)
    with col_ai:
        if st.button("Run AI optimizer (calculate suggested green times)"):
            # runs optimizer and stores suggestions in session_state (not persistent file)
            # suggestions are calculated on the fly later when rendering
            st.success("AI optimizer evaluated for " + selected_area)
    with col_clear:
        if st.button("Clear resolved reports (for this area)"):
            for r in st.session_state.reports:
                if r["area"] == selected_area and r["status"] == "Resolved":
                    # nothing special, they already resolved; this button is informational
                    pass
            st.info("No-op: resolved reports persist in history (you can filter below).")

    # Build snapshot for selected area
    snapshot = st.session_state.snapshot[selected_area]

    # Merge reports into flags
    # For each node, find accident_flag and emergency_flag
    node_flags = {}
    for node in AREAS[selected_area]["nodes"].keys():
        node_reports = [r for r in st.session_state.reports if r["area"]==selected_area and r["node"]==node and r["status"]=="Pending"]
        accident_flag = any(not r["emergency"] for r in node_reports)
        emergency_flag = any(r["emergency"] for r in node_reports)
        node_flags[node] = {"accident": accident_flag, "emergency": emergency_flag}

    # Build signals table
    rows = []
    for node, vehicles in snapshot.items():
        flags = node_flags[node]
        suggested_green = compute_green_time(vehicles, flags["accident"], flags["emergency"])
        suggested_status = suggested_status_from_green(suggested_green)
        override = st.session_state.signal_overrides.get(selected_area, {}).get(node)
        effective_status = override["status"] if override else suggested_status
        effective_cycle = override["cycle"] if override else suggested_green
        rows.append({
            "Intersection": node,
            "Vehicles": vehicles,
            "Accident(Pending)": "Yes" if flags["accident"] else "No",
            "Emergency(Pending)": "Yes" if flags["emergency"] else "No",
            "AI_green_suggested_s": suggested_green,
            "AI_status_suggested": suggested_status,
            "Effective_status": effective_status,
            "Effective_cycle_s": effective_cycle
        })
    df_signals = pd.DataFrame(rows).set_index("Intersection")

    # Layout: left graph + right controls
    left, right = st.columns([2,1])
    with left:
        st.subheader(f"🗺 Area Map — {selected_area}")
        # draw graph with Plotly
        nodes_pos = AREAS[selected_area]["nodes"]
        edges = AREAS[selected_area]["edges"]
        fig = go.Figure()
        # edges
        for u,v in edges:
            x0,y0 = nodes_pos[u]
            x1,y1 = nodes_pos[v]
            # calculate avg vehicles for color weight
            w = (snapshot[u] + snapshot[v]) / 2
            color = "#2ECC71" if w < 60 else ("#F1C40F" if w < 120 else "#E74C3C")
            fig.add_trace(go.Scatter(x=[x0,x1], y=[y0,y1], mode="lines",
                                     line=dict(width=6, color=color),
                                     hoverinfo="text", text=[f"{u} -> {v}: approx {int(w)} vehicles"]))
        # nodes
        for node, (x,y) in nodes_pos.items():
            row = df_signals.loc[node]
            if row["Accident(Pending)"] == "Yes":
                marker_color = "red"
                symbol = "triangle-up"
            else:
                # color by effective_status
                if row["Effective_status"] == "green":
                    marker_color = "#2ECC71"
                elif row["Effective_status"] == "yellow":
                    marker_color = "#F1C40F"
                else:
                    marker_color = "#E74C3C"
                symbol = "circle"
            hover = f"{node}<br>Vehicles: {row['Vehicles']}<br>AI green: {row['AI_green_suggested_s']}s<br>Effective: {row['Effective_status']} ({row['Effective_cycle_s']}s)"
            fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers+text",
                                     marker=dict(size=28, color=marker_color, symbol=symbol),
                                     text=[node], textposition="bottom center",
                                     hoverinfo="text", hovertext=hover))
        fig.update_layout(height=650, showlegend=False, margin=dict(l=10,r=10,t=10,b=10), xaxis=dict(visible=False), yaxis=dict(visible=False))
        st.plotly_chart(fig, use_container_width=True)

        st.markdown("### 🔔 Active (Pending) Incident Reports")
        pending_reports = [r for r in st.session_state.reports if r["area"]==selected_area and r["status"]=="Pending"]
        if pending_reports:
            for r in pending_reports:
                if r["emergency"]:
                    st.warning(f"EMERGENCY #{r['id']} at {r['node']}: {r['desc']} (reported {r['time']})")
                else:
                    st.info(f"#{r['id']} at {r['node']}: {r['desc']} (reported {r['time']})")
        else:
            st.success("No pending incidents in this area ✅")

    with right:
        st.subheader("⚙ Signal Table & Override")
        st.dataframe(df_signals)

        st.markdown("**Override a signal** (admin can override AI suggestions)")
        pick_node = st.selectbox("Intersection", list(snapshot.keys()), key="ov_node")
        ov_status = st.selectbox("Status", ["green","yellow","red"], key="ov_status")
        ov_cycle = st.number_input("Cycle seconds", min_value=5, max_value=300, value=int(df_signals.loc[pick_node,"Effective_cycle_s"]), key="ov_cycle")
        if st.button("Apply override"):
            st.session_state.signal_overrides.setdefault(selected_area, {})[pick_node] = {"status": ov_status, "cycle": int(ov_cycle), "by": ADMIN_USER, "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
            st.success(f"Override applied to {pick_node}: {ov_status} for {ov_cycle}s")
            st.experimental_rerun()

        st.markdown("---")
        st.subheader("📋 Incident History (all statuses)")
        history = [r for r in st.session_state.reports if r["area"]==selected_area]
        if history:
            df_h = pd.DataFrame(history)
            st.dataframe(df_h[["id","node","desc","emergency","time","status"]])
            st.markdown("**Acknowledge / Resolve**")
            pending_ids = [r["id"] for r in history if r["status"]=="Pending"]
            if pending_ids:
                chosen = st.selectbox("Choose pending report id", pending_ids, key="ack_select")
                if st.button("Acknowledge"):
                    for r in st.session_state.reports:
                        if r["id"]==chosen:
                            r["status"] = "Acknowledged"
                            st.success(f"Report #{chosen} acknowledged")
                if st.button("Resolve"):
                    for r in st.session_state.reports:
                        if r["id"]==chosen:
                            r["status"] = "Resolved"
                            st.success(f"Report #{chosen} resolved")
            else:
                st.info("No pending reports to action")
        else:
            st.info("No incident history for this area yet")

    # Route suggestion panel (admin)
    st.markdown("---")
    st.subheader("🧭 Route Suggestion (Admin) — pick start & end")
    start = st.selectbox("Start", list(snapshot.keys()), key="admin_start")
    end = st.selectbox("End", [n for n in snapshot.keys() if n!=start], key="admin_end")
    # build weighted directed graph for routing (weight = vehicles at u + big penalty if accident)
    W = nx.DiGraph()
    W.add_nodes_from(snapshot.keys())
    for u,v in AREAS[selected_area]["edges"]:
        w = snapshot[u] + (500 if node_flags[u]["accident"] else 0)
        W.add_edge(u, v, weight=w)
    try:
        route = nx.shortest_path(W, source=start, target=end, weight="weight")
        st.info(f"Suggested route: {' → '.join(route)}")
    except Exception:
        st.error("No route found for that pair (graph may be disconnected)")

# -------------------------
# USER role
# -------------------------
else:
    st.header("👥 User Portal — Report Incident & Get Route")
    st.write("This is the public user interface for reporting incidents and getting suggested routes.")
    user_area = st.selectbox("Select area", list(AREAS.keys()), key="user_area_select")
    st.markdown("### 🚨 Report an Incident (User)")
    with st.form("user_report_form"):
        node = st.selectbox("Intersection", list(AREAS[user_area]["nodes"].keys()))
        desc = st.text_area("Brief description (what happened?)")
        emergency = st.checkbox("Emergency? (ambulance/fire required)", value=False)
        submitted = st.form_submit_button("Submit Report")
        if submitted:
            rid = st.session_state.report_id
            st.session_state.report_id += 1
            st.session_state.reports.append({
                "id": rid,
                "area": user_area,
                "node": node,
                "desc": desc,
                "emergency": emergency,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "status": "Pending"
            })
            # bump snapshot to simulate traffic getting worse at that node
            st.session_state.snapshot[user_area][node] = st.session_state.snapshot[user_area].get(node, 20) + (80 if emergency else 30)
            st.success(f"Report submitted (ID #{rid}). Authorities will be notified.")

    st.markdown("---")
    st.subheader("🧭 Get Suggested Route (User)")
    # Use current snapshot for user_area
    snap = st.session_state.snapshot[user_area]
    start = st.selectbox("Start", list(snap.keys()), key="user_start")
    end = st.selectbox("End", [n for n in snap.keys() if n!=start], key="user_end")
    if st.button("Get route"):
        # weighted by vehicles + penalty for accident
        W = nx.DiGraph()
        W.add_nodes_from(snap.keys())
        for u,v in AREAS[user_area]["edges"]:
            w = snap[u] + (500 if any(r for r in st.session_state.reports if r["area"]==user_area and r["node"]==u and r["status"]=="Pending") else 0)
            W.add_edge(u, v, weight=w)
        try:
            route = nx.shortest_path(W, source=start, target=end, weight="weight")
            st.success(f"Suggested route: {' → '.join(route)}")
            # show quick reasons
            congested_nodes = [n for n in route if snap[n] > 100]
            if congested_nodes:
                st.warning(f"Note: route passes through congested nodes: {', '.join(congested_nodes)}")
        except Exception:
            st.error("No available path (graph may be disconnected).")

    st.markdown("---")
    st.subheader("📣 Active incidents in your area")
    area_pending = [r for r in st.session_state.reports if r["area"]==user_area and r["status"]=="Pending"]
    if area_pending:
        for r in area_pending:
            st.write(f"#{r['id']} at {r['node']} — {r['desc']} — Emergency: {r['emergency']} — {r['time']}")
    else:
        st.write("No active incidents reported in this area.")
