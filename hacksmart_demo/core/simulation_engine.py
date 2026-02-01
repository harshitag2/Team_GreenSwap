import math
import numpy as np
from typing import List, Dict, Any

class SimulationEngine:
    """Core simulation engine implementing the mathematical models (M/M/c Queue)"""
    
    def __init__(self):
        # Default configurable parameters
        self.alpha = 1000  # Fixed cost coefficient (₹/hour)
        self.beta = 50     # Wait time cost coefficient (₹/min)
        self.gamma = 200   # Lost swap cost coefficient (₹/swap)
        
    def calculate_wait_time(self, c_i: float, rho_i: float, lambda_i: float) -> float:
        """
        Calculate average wait time using M/M/c queue formula
        """
        if rho_i >= 1.0:
            return 60.0  # Cap at 60 minutes if system is saturated
        
        # Erlang C formula approximation
        numerator = (c_i * rho_i) ** c_i * rho_i
        denominator = math.factorial(int(c_i)) * (1 - rho_i) ** 2 * lambda_i
        
        # P_0,i approximation (probability of zero customers)
        p_0 = 1.0 / (1 + (c_i * rho_i) ** c_i / math.factorial(int(c_i)))
        
        wait_time = (numerator / denominator) * p_0 if denominator > 0 else 0
        return max(0, min(wait_time, 60))  # Bound between 0-60 minutes
    
    def calculate_lost_swaps(self, lambda_i: float, p_k: float) -> float:
        return lambda_i * p_k
    
    def calculate_idle_inventory(self, c_i: float, lambda_i: float, mu_i: float) -> float:
        return max(0, c_i - (lambda_i / mu_i))
    
    def calculate_utilization(self, lambda_i: float, c_i: float, mu_i: float) -> float:
        return min(1.0, lambda_i / (c_i * mu_i))
    
    def calculate_cost(self, c_i: float, lambda_i: float, wait_time: float, lost_swaps: float) -> float:
        fixed_cost = self.alpha * c_i
        wait_cost = self.beta * lambda_i * wait_time
        lost_swap_cost = self.gamma * lost_swaps
        return fixed_cost + wait_cost + lost_swap_cost
    
    def distribute_total_demand(self, total_demand_series: List[float], weights: List[float]) -> List[List[int]]:
        """
        Distribute total city demand among stations ensuring integer values and exact sum.
        """
        n_stations = len(weights)
        n_hours = len(total_demand_series)
        
        # Initialize result table: [station][hour]
        distributed_demand = [[0] * n_hours for _ in range(n_stations)]
        
        for h in range(n_hours):
            total_d = total_demand_series[h]
            
            # 1. Calculate raw shares
            raw_demands = [total_d * w for w in weights]
            
            # 2. Integer part
            int_demands = [int(d) for d in raw_demands]
            
            # 3. Fractional remainder
            remainders = [d - int(d) for d, int_d in zip(raw_demands, int_demands)]
            
            # 4. Distribute dust (diff) to highest remainders
            diff = int(round(total_d)) - sum(int_demands)
            
            # Sort indices by remainder descending
            sorted_indices = np.argsort(remainders)[::-1]
            
            for i in range(diff):
                idx = sorted_indices[i % n_stations]
                int_demands[idx] += 1
                
            # Assign to matrix
            for s in range(n_stations):
                distributed_demand[s][h] = int_demands[s]
                
        return distributed_demand

    def simulate_station(self, station: Dict, time_horizon_hours: int, surge_config: Dict = None, custom_demand_series: List[int] = None) -> Dict:
        """
        Run simulation for a single station over time horizon.
        """
        results = {
            'time': [],
            'wait_time': [],
            'lost_swaps': [],
            'idle_inventory': [],
            'utilization': [],
            'cost': []
        }
        
        # Simulate minute by minute
        for minute in range(time_horizon_hours * 60):
            hour = minute / 60.0
            
            lambda_i = 0
            
            if custom_demand_series:
                # Use data-driven hourly demand
                hour_idx = int(hour) % 24
                # Use the provided integer demand for this hour
                if hour_idx < len(custom_demand_series):
                    lambda_i = custom_demand_series[hour_idx]
                else:
                    lambda_i = custom_demand_series[-1] # Clamp
            else:
                # Fallback: Synthetic Model
                base_lambda = station['arrival_rate']
                time_factor = 1.0 + 0.3 * np.sin(2 * np.pi * hour / 24)  # Daily cycle
                
                # Apply Surge Logic
                surge_multiplier = 1.0
                if surge_config:
                    current_min_of_day = minute % (24 * 60)
                    start = surge_config['start_min']
                    end = surge_config['end_min']
                    factor = surge_config['factor']
                    
                    in_surge = False
                    if start <= end:
                        if start <= current_min_of_day <= end:
                            in_surge = True
                    else: # Crosses midnight
                        if current_min_of_day >= start or current_min_of_day <= end:
                            in_surge = True
                    
                    if in_surge:
                        surge_multiplier = factor
    
                lambda_i = base_lambda * time_factor * station.get('demand_multiplier', 1.0) * surge_multiplier
            
            c_i = station['chargers']
            mu_i = station['service_rate']
            
            # Calculate metrics
            rho_i = self.calculate_utilization(lambda_i, c_i, mu_i)
            wait_time = self.calculate_wait_time(c_i, rho_i, lambda_i)
            
            # Probability of being full (simplified)
            p_k = max(0, (rho_i - 0.8) / 0.2) if rho_i > 0.8 else 0
            lost_swaps = self.calculate_lost_swaps(lambda_i, p_k)
            
            idle_inv = self.calculate_idle_inventory(c_i, lambda_i, mu_i)
            cost = self.calculate_cost(c_i, lambda_i, wait_time, lost_swaps)
            
            # Store results (sample every 30 minutes to reduce data size)
            if minute % 30 == 0:
                results['time'].append(hour)
                results['wait_time'].append(wait_time)
                results['lost_swaps'].append(lost_swaps)
                results['idle_inventory'].append(idle_inv)
                results['utilization'].append(rho_i * 100)
                results['cost'].append(cost)
        
        return results
