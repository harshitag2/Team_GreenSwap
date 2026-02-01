import streamlit as st
import time
import os
import folium
from streamlit_folium import st_folium
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
import numpy as np
import base64
from datetime import datetime
import streamlit.components.v1 as components

# Import Services and Core
from utils.paths import LOGO_PATH
from core.simulation_engine import SimulationEngine
from core.battery_simulation import BatterySimulation
from core.rebalancing import optimize_rebalancing
from services.demand_service import DemandService
from services.scenario_service import ScenarioService

# Page configuration
st.set_page_config(
    page_title="HackSmart Digital Twin",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Stability
if st.session_state.get('needs_refresh'):
    st.session_state.needs_refresh = False
    st.rerun()

# CSS
st.markdown("""
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
    :root { --primary-blue: #0A2647; --accent-blue: #205295; --muted-bg: #F0F4F8; }
    .stApp { background-color: var(--muted-bg); }
    section[data-testid="stSidebar"] { background-color: #FFFFFF; }
    
    .kpi-card { background: white; border-radius: 16px; padding: 20px; text-align: center; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }
    .kpi-value { font-size: 26px; font-weight: 700; color: var(--primary-blue); }
    .kpi-label { font-size: 13px; font-weight: 500; color: #546E7A; text-transform: uppercase; }
    
    .stButton>button { background: linear-gradient(135deg, #0A2647 0%, #173B66 100%); color: white; border-radius: 12px; height: 50px; }
    [data-testid="stMetricValue"] { font-size: 40px; color: var(--primary-blue); }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------
# INITIALIZATION
# ---------------------------------------------------------------------
def get_fixed_baseline_kpis():
    return {'avg_wait': 4.12, 'lost_swaps': 21.90, 'idle_inventory': 35.07, 'utilization': 64.93, 'cost': 178916.67}

if 'stations' not in st.session_state:
    st.session_state.stations = DemandService.load_stations()
    st.session_state.sim_engine = SimulationEngine()
    st.session_state.baseline_kpis = get_fixed_baseline_kpis()
    st.session_state.scenario_stations = None
    st.session_state.scenario_kpis = None
    st.session_state.scenario_result = None
    st.session_state.voronoi_geojson = None
    st.session_state.scenario_config = {'demand_changes': {}, 'infrastructure_changes': {}, 'new_stations': []}

# Load Profiles
if 'demand_profiles' not in st.session_state:
    wd, we = DemandService.load_calibration_data()
    st.session_state.demand_profiles = {'weekday': wd, 'weekend': we} if wd else None

# Voronoi
if 'voronoi_geojson' not in st.session_state or st.session_state.voronoi_geojson is None:
    from core.spatial_utils import generate_voronoi_polygons
    v = generate_voronoi_polygons(st.session_state.stations, DemandService.load_boundary(), DemandService.load_pois())
    st.session_state.voronoi_geojson = v

# ---------------------------------------------------------------------
# SIDEBAR
# ---------------------------------------------------------------------
with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(str(LOGO_PATH), use_container_width=True)
    else:
        st.markdown("### GREENSWAP")
    
    if '_pending_page' in st.session_state:
        st.session_state.page = st.session_state.pop('_pending_page')
        
    page = st.radio("Navigation", ["Dashboard Home", "Scenario Builder", "Results Analysis", "Rebalancing Tool"], key="page")

# ---------------------------------------------------------------------
# PAGE ROUTING
# ---------------------------------------------------------------------

if page == "Rebalancing Tool":
    st.markdown("### ⚖️ Network Rebalancing")
    col1, col2 = st.columns([1, 2])
    with col1:
        if st.button("Analyze & Optimize (17:00)", type="primary"):
            with st.spinner("Simulating..."):
                sim = BatterySimulation(st.session_state.stations, DemandService.load_data(), days=1)
                sim.run_until(17*60)
                
                snapshot_map = {}
                demand_map = {}
                for sid in sim.stations.keys():
                    snap = sim.get_station_snapshot(sid)
                    if snap: snapshot_map[sid] = snap
                    demand_map[sid] = {17: sim.get_hourly_demand(sid, 17)}
                
                res = optimize_rebalancing(snapshot_map, demand_map, 17)
                st.session_state.rebalancing_results = res
                st.session_state.rebalancing_snapshot = snapshot_map
                st.success("Optimization Done!")
    
    with col2:
        if 'rebalancing_results' in st.session_state:
            r = st.session_state.rebalancing_results
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Initial Wait", f"{r['initial_wait']:.1f}m")
            c2.metric("Final Wait", f"{r['final_wait']:.1f}m", f"{r['final_wait']-r['initial_wait']:.1f}m")
            c3.metric("Cost", f"₹{r['shuffled_count']*20}")
            c4.metric("Moves", r['shuffled_count'])
            
            data = []
            for sid, chg in r['changes'].items():
                init = st.session_state.rebalancing_snapshot[sid]['charged']
                data.append({"Station": sid, "Initial": init, "Change": f"{chg:+d}", "Final": init+chg})
            st.dataframe(pd.DataFrame(data))

elif page == "Dashboard Home":
    st.markdown("### 📊 Dashboard")
    kpis = st.session_state.baseline_kpis
    cols = st.columns(5)
    cols[0].metric("Avg Wait", f"{kpis['avg_wait']}m")
    cols[1].metric("Lost Swaps", f"{kpis['lost_swaps']}%")
    cols[2].metric("Idle", f"{kpis['idle_inventory']}%")
    cols[3].metric("Utilization", f"{kpis['utilization']}%")
    
    st.markdown("---")
    
    m = folium.Map(location=[28.6139, 77.2090], zoom_start=11, tiles='CartoDB Positron')
    
    if st.session_state.voronoi_geojson:
        folium.GeoJson(st.session_state.voronoi_geojson,
            style_function=lambda x: {'fillColor': '#2ecc71', 'color': '#2c3e50', 'weight': 1, 'fillOpacity': 0.2},
            tooltip=folium.GeoJsonTooltip(fields=['name'])
        ).add_to(m)
        
    for s in st.session_state.stations:
        folium.CircleMarker([s['lat'], s['lon']], radius=10, color='#2ecc71', fill=True, tooltip=s['name']).add_to(m)
        
    st_folium(m, height=500, use_container_width=True)

elif page == "Scenario Builder":
    st.markdown("### 🛠️ Scenario Builder")
    
    t1, t2 = st.tabs(["Demand", "Infrastructure"])
    with t1:
        g_mult = st.slider("Global Demand Multiplier", 0.5, 2.0, 1.0)
        st.session_state.scenario_config['global_demand'] = {'base_multiplier': g_mult}
    with t2:
        with st.expander("Add New Station"):
            name = st.text_input("Name", "New Station")
            lat = st.number_input("Lat", 28.61)
            lon = st.number_input("Lon", 77.21)
            if st.button("Add"):
                st.session_state.scenario_config['new_stations'].append({
                    'id': f"NEW_{len(st.session_state.scenario_config['new_stations'])}",
                    'name': name, 'lat': lat, 'lon': lon, 'chargers': 8, 'inventory_cap': 35, 
                    'arrival_rate': 5.0, 'service_rate': 0.5, 'is_new': True
                })
                st.success("Added")

    if st.button("🚀 Run Simulation", type="primary"):
        with st.spinner("Running..."):
            # Prepare stations
            input_stations = [s.copy() for s in st.session_state.stations]
            input_stations.extend(st.session_state.scenario_config['new_stations'])
            st.session_state.scenario_stations = input_stations
            
            # Redistribute Areas (Voronoi) if new stations added
            new_payload = st.session_state.scenario_config['new_stations'][-1] if st.session_state.scenario_config['new_stations'] else None
            if new_payload:
                res = ScenarioService.run_redistribution([], new_payload)
                st.session_state.scenario_result = res
            
            # Calculate Demand Weights
            # Use Voronoi index if available, else usage rate
            weights = []
            geo_source = st.session_state.scenario_result if st.session_state.scenario_result else st.session_state.voronoi_geojson
            
            idx_map = {}
            if geo_source:
                for f in geo_source['features']:
                    idx_map[f['properties'].get('id')] = f['properties'].get('demand_index', 0)
            
            for s in input_stations:
                w = idx_map.get(s['id'], s.get('arrival_rate', 1.0))
                weights.append(max(0.001, w))
            
            # Normalize and Distribute
            wd_prof = st.session_state.demand_profiles['weekday']
            curve = [wd_prof[h] * g_mult for h in range(24)]
            dist_mat = ScenarioService.calculate_distributed_demand(curve, [w/sum(weights) for w in weights])
            scen_df = ScenarioService.prepare_scenario_demand_df(input_stations, dist_mat)
            
            # Run
            res, kpis = ScenarioService.run_simulation(input_stations, days=7, custom_demand_df=scen_df)
            st.session_state.scenario_kpis = kpis
            st.session_state.simulation_results = res
            st.session_state._pending_page = "Results Analysis"
            st.rerun()

elif page == "Results Analysis":
    if not st.session_state.scenario_kpis:
        st.warning("Run a scenario first.")
    else:
        st.markdown("### Results")
        base = st.session_state.baseline_kpis
        scen = st.session_state.scenario_kpis
        
        c1, c2, c3 = st.columns(3)
        c1.metric("Avg Wait", f"{scen['avg_wait']}m", f"{scen['avg_wait']-base['avg_wait']:.2f}m", delta_color="inverse")
        c2.metric("Lost Swaps", f"{scen['lost_swaps']}%", f"{scen['lost_swaps']-base['lost_swaps']:.2f}%", delta_color="inverse")
        
        # Charts
        fig = go.Figure(data=[
            go.Bar(name='Baseline', x=['Wait', 'Lost', 'Util'], y=[base['avg_wait'], base['lost_swaps'], base['utilization']]),
            go.Bar(name='Scenario', x=['Wait', 'Lost', 'Util'], y=[scen['avg_wait'], scen['lost_swaps'], scen['utilization']])
        ])
        st.plotly_chart(fig, use_container_width=True)

