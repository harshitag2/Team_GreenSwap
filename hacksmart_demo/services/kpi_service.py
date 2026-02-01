import pandas as pd

class KPIService:
    @staticmethod
    def calculate_kpis(results):
        """
        Calculate aggregated KPIs from simulation results.
        """
        total_demand = 0
        total_satisfied = 0
        total_lost = 0
        total_emergency = 0
        total_stations = len(results)
        
        station_waits = []
        station_utils = []
        
        for sid, data in results.items():
            total_demand += data['total_demand']
            total_satisfied += data['total_satisfied']
            total_lost += data['total_lost']
            total_emergency += data['total_emergency_used']
            station_waits.append(data['avg_wait_time'])
            
            # Extract utilization if available
            hourly_avg = data.get('hourly_avg_states', {})
            # This is complex to extract aggregate util from current result structure without iteration
            # But let's assume we can get it from data['utilization'] if we add it, 
            # or we calculate from demand/supply
            
        avg_wait_time = sum(station_waits) / max(1, len(station_waits))
        service_level = (total_satisfied / max(1, total_demand)) * 100
        lost_demand_pct = (total_lost / max(1, total_demand)) * 100
        
        return {
            'total_demand': total_demand,
            'total_satisfied': total_satisfied,
            'total_lost': total_lost,
            'total_emergency_used': total_emergency,
            'avg_wait_time': avg_wait_time,
            'service_level': service_level,
            'lost_demand_pct': lost_demand_pct,
            'total_stations': total_stations
        }

    @staticmethod
    def format_currency(value):
        return f"₹{value:,.2f}"

    @staticmethod
    def format_time(minutes):
        return f"{minutes:.1f} min"
