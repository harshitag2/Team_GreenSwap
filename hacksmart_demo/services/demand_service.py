import streamlit as st
import pandas as pd
import geopandas as gpd
import json
import os
from utils.paths import STATIONS_FILE, FULL_DATASET_CSV, DELHI_BOUNDARY, DELHI_POIS, HACKSMART_FRONTEND_XLSX

class DemandService:
    @staticmethod
    @st.cache_data
    def load_stations():
        if os.path.exists(STATIONS_FILE):
            with open(STATIONS_FILE, 'r') as f:
                return json.load(f)
        # Fallback stations if file missing
        return [
            {
                'id': 'ST001', 'name': 'Connaught Place Hub',
                'lat': 28.6315, 'lon': 77.2167,
                'chargers': 12, 'bays': 4, 'inventory_cap': 50,
                'arrival_rate': 8.5, 'service_rate': 0.5, 'status': 'healthy'
            },
            # Add more defaults if needed or return empty
        ]

    @staticmethod
    @st.cache_data
    def load_data():
        return pd.read_csv(FULL_DATASET_CSV)

    @staticmethod
    @st.cache_data
    def load_boundary():
        return gpd.read_file(DELHI_BOUNDARY)

    @staticmethod
    @st.cache_data
    def load_pois():
        return gpd.read_file(DELHI_POIS)

    @staticmethod
    @st.cache_data
    def load_calibration_data():
        """
        Loads demand profiles from Excel or CSV.
        Returns: (weekday_profile, weekend_profile)
        """
        try:
            if os.path.exists(HACKSMART_FRONTEND_XLSX):
                df = pd.read_excel(HACKSMART_FRONTEND_XLSX)
                if 'hour' in df.columns and 'delhi_demand' in df.columns:
                    profile = df.groupby('hour')['delhi_demand'].mean().to_dict()
                    return profile, profile
            
            if os.path.exists(FULL_DATASET_CSV):
                df = pd.read_csv(FULL_DATASET_CSV)
                if 'day_type' not in df.columns:
                    if 'is_weekend' in df.columns:
                        df['day_type'] = df['is_weekend'].apply(lambda x: 'weekend' if x else 'weekday')
                    else:
                        df['day_type'] = 'weekday'
                
                wd_profile = df[df['day_type'] == 'weekday'].groupby('hour')['delhi_demand'].mean().to_dict()
                we_profile = df[df['day_type'] != 'weekday'].groupby('hour')['delhi_demand'].mean().to_dict()
                return wd_profile, we_profile
                
        except Exception as e:
            print(f"Error loading calibration data: {e}")
        
        return None, None

    @staticmethod
    @st.cache_data
    def get_total_demand_for_days(days=7):
        try:
            if os.path.exists(HACKSMART_FRONTEND_XLSX):
                df = pd.read_excel(HACKSMART_FRONTEND_XLSX)
                return int(df.head(days * 24)['delhi_demand'].sum())
            elif os.path.exists(FULL_DATASET_CSV):
                df = pd.read_csv(FULL_DATASET_CSV)
                return int(df.head(days * 24)['delhi_demand'].sum())
        except:
            pass
        return 0

    @staticmethod
    def get_excel_data_raw():
        """Raw excel data for plotting city demand"""
        if os.path.exists(HACKSMART_FRONTEND_XLSX):
            return pd.read_excel(HACKSMART_FRONTEND_XLSX)
        return None
