import streamlit as st
import pandas as pd
from core.spatial_utils import redistribute_scenario_demand
from core.battery_simulation import BatterySimulation
from core.simulation_engine import SimulationEngine
from services.demand_service import DemandService

class ScenarioService:
    @staticmethod
    def get_stations():
        return DemandService.load_stations()
        
    @staticmethod
    def run_redistribution(disabled_ids, new_station_payload):
        stations = ScenarioService.get_stations()
        boundary = DemandService.load_boundary()
        pois = DemandService.load_pois()
        return redistribute_scenario_demand(stations, boundary, pois, new_station_payload, disabled_ids)
        
    @staticmethod
    def run_simulation(station_configs, days=7, custom_demand_df=None):
        if custom_demand_df is None:
            demand_df = DemandService.load_data()
        else:
            demand_df = custom_demand_df
            
        sim = BatterySimulation(station_configs, demand_df, days=days)
        results = sim.run()
        kpis = sim.get_day7_results_dict()
        return results, kpis

    @staticmethod
    def calculate_distributed_demand(total_demand_curve, weights):
        engine = SimulationEngine()
        dist_matrix = engine.distribute_total_demand(total_demand_curve, weights)
        return dist_matrix

    @staticmethod
    def prepare_scenario_demand_df(scenario_stations, dist_matrix, days=7):
        scenario_demand_data = {}
        for i, station in enumerate(scenario_stations):
            sid = station['id']
            if i < len(dist_matrix):
                day_profile = dist_matrix[i]
                full_profile = day_profile * days
                scenario_demand_data[f"{sid}_demand"] = full_profile
        
        return pd.DataFrame(scenario_demand_data)
