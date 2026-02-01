
import simpy
import pandas as pd
import numpy as np
from collections import defaultdict

class Battery:
    """Represents a single battery with timer-based charging state."""
    def __init__(self, battery_id, initial_soc=100.0):
        self.id = battery_id
        self.soc = initial_soc  # State of Charge (0-100%)
        # Timer: minutes remaining to 100% charge
        # 0% -> 100% = 180 min, so timer = (100 - soc) * 1.8
        self.timer = self._calculate_timer(initial_soc)
        
        # State: 'charged', 'charging', 'depleted'
        if initial_soc >= 100.0:
            self.state = 'charged'
            self.timer = 0
        elif self.timer > 0:
            self.state = 'charging'
        else:
            self.state = 'depleted'
    
    def _calculate_timer(self, soc):
        return max(0, (100.0 - soc) * 1.8)
    
    def get_soc_from_timer(self):
        return max(0, 100.0 - (self.timer / 1.8))


class Station:
    """Represents a swap station with timer-based battery management."""
    def __init__(self, env, station_id, name, num_chargers, total_batteries):
        self.env = env
        self.station_id = station_id
        self.name = name
        self.num_chargers = num_chargers
        self.total_batteries = total_batteries
        
        self.FULL_CHARGE_TIMER = 0
        self.EMERGENCY_THRESHOLD = 18
        self.DEPLETED_TIMER = int((100.0 - 15.0) * 1.8)  # 153 minutes
        
        self.charged_batteries = []
        self.charging_batteries = []
        self.depleted_batteries = []
        
        for i in range(total_batteries):
            battery = Battery(f"{station_id}_B{i:03d}", initial_soc=100.0)
            battery.state = 'charged'
            battery.timer = 0
            self.charged_batteries.append(battery)
        
        self.stats = {
            'hourly_demand': [],
            'hourly_satisfied': [],
            'hourly_lost': [],
            'hourly_emergency_used': [],
            'hourly_wait_times': [],
            'hourly_lost_swap_count': [],
            'minute_snapshots': []
        }
        self.current_hour_emergency = 0
    
    def get_state_counts(self):
        return {
            'charged': len(self.charged_batteries),
            'charging': len(self.charging_batteries),
            'depleted': len(self.depleted_batteries),
            'total': len(self.charged_batteries) + len(self.charging_batteries) + len(self.depleted_batteries)
        }
    
    def calculate_wait_time(self, demand):
        fully_charged = len(self.charged_batteries)
        charging_90_plus = sum(1 for b in self.charging_batteries if b.timer <= self.EMERGENCY_THRESHOLD)
        available = fully_charged + charging_90_plus
        
        if available >= demand:
            return 0
        
        batteries_below_90 = [b for b in self.charging_batteries if b.timer > self.EMERGENCY_THRESHOLD]
        
        if not batteries_below_90:
            if self.depleted_batteries:
                return 135
            return 0
        
        batteries_below_90.sort(key=lambda b: b.timer)
        closest = batteries_below_90[0]
        wait_time = closest.timer - self.EMERGENCY_THRESHOLD
        
        return max(0, wait_time)

    def process_swap_demand(self, demand):
        satisfied = 0
        remaining_demand = demand
        self.current_hour_emergency = 0
        
        from_charged = min(remaining_demand, len(self.charged_batteries))
        for _ in range(from_charged):
            given_battery = self.charged_batteries.pop(0)
            given_battery.soc = 15.0
            given_battery.timer = self.DEPLETED_TIMER
            given_battery.state = 'depleted'
            self.depleted_batteries.append(given_battery)
            satisfied += 1
            remaining_demand -= 1
        
        if remaining_demand > 0 and len(self.charged_batteries) == 0:
            self.charging_batteries.sort(key=lambda b: b.timer)
            still_charging = []
            for battery in self.charging_batteries:
                if battery.timer <= self.EMERGENCY_THRESHOLD:
                    battery.soc = battery.get_soc_from_timer()
                    battery.timer = 0
                    battery.state = 'charged'
                    self.charged_batteries.append(battery)
                    self.current_hour_emergency += 1
                else:
                    still_charging.append(battery)
            self.charging_batteries = still_charging
            
            from_emergency = min(remaining_demand, len(self.charged_batteries))
            for _ in range(from_emergency):
                given_battery = self.charged_batteries.pop(0)
                given_battery.soc = 15.0
                given_battery.timer = self.DEPLETED_TIMER
                given_battery.state = 'depleted'
                self.depleted_batteries.append(given_battery)
                satisfied += 1
                remaining_demand -= 1
        
        lost = remaining_demand
        
        self.stats['hourly_demand'].append(demand)
        self.stats['hourly_satisfied'].append(satisfied)
        self.stats['hourly_lost'].append(lost)
        self.stats['hourly_emergency_used'].append(self.current_hour_emergency)
        
        initial_charged = len(self.charged_batteries) + satisfied
        initial_shortfall = demand - initial_charged
        if initial_shortfall > 0:
            batteries_30min = sum(
                1 for b in self.charging_batteries 
                if b.timer <= self.EMERGENCY_THRESHOLD + 30
            )
            lost_swap_new = max(0, initial_shortfall - batteries_30min - self.current_hour_emergency)
        else:
            lost_swap_new = 0
        self.stats['hourly_lost_swap_count'].append(lost_swap_new)
        
        wait_time = self.calculate_wait_time(1)
        self.stats['hourly_wait_times'].append(wait_time)
        
        return satisfied, lost
    
    def charge_step(self):
        while len(self.charging_batteries) < self.num_chargers and len(self.depleted_batteries) > 0:
            battery = self.depleted_batteries.pop(0)
            battery.state = 'charging'
            self.charging_batteries.append(battery)
        
        still_charging = []
        for battery in self.charging_batteries:
            battery.timer -= 1
            if battery.timer <= self.FULL_CHARGE_TIMER:
                battery.timer = 0
                battery.soc = 100.0
                battery.state = 'charged'
                self.charged_batteries.append(battery)
            else:
                battery.soc = battery.get_soc_from_timer()
                still_charging.append(battery)
        self.charging_batteries = still_charging
    
    def record_snapshot(self, minute):
        state = self.get_state_counts()
        state['minute'] = minute
        state['hour'] = minute // 60
        state['charger_utilization'] = (len(self.charging_batteries) / self.num_chargers) * 100 if self.num_chargers > 0 else 0
        
        if self.charging_batteries:
            state['avg_charging_timer'] = sum(b.timer for b in self.charging_batteries) / len(self.charging_batteries)
        else:
            state['avg_charging_timer'] = 0
        self.stats['minute_snapshots'].append(state)


class BatterySimulation:
    def __init__(self, stations_data, demand_df, days=7):
        self.days = days
        self.total_minutes = days * 24 * 60
        self.station_configs = stations_data
        
        # Use first N days
        self.demand_df = demand_df.head(days * 24).copy()
        
        self.station_demand_cols = {}
        for s in self.station_configs:
            sid = s['id']
            col_name = f"{sid}_demand"
            self.station_demand_cols[sid] = col_name if col_name in self.demand_df.columns else None
        
        self.env = simpy.Environment()
        self.stations = {}
        for s in self.station_configs:
            station = Station(
                env=self.env,
                station_id=s['id'],
                name=s['name'],
                num_chargers=s['chargers'],
                total_batteries=s['inventory_cap']
            )
            self.stations[s['id']] = station
        
        self.started = False

    def get_hourly_demand(self, station_id, hour_index):
        if hour_index >= len(self.demand_df):
            return 0
        
        col = self.station_demand_cols.get(station_id)
        if col:
            return int(self.demand_df.iloc[hour_index][col])
        else:
            total = self.demand_df.iloc[hour_index]['delhi_demand']
            n_stations = len(self.stations)
            return int(total / n_stations)
    
    def station_process(self, station):
        for minute in range(self.total_minutes):
            hour_index = minute // 60
            minute_in_hour = minute % 60
            
            if minute_in_hour == 0:
                demand = self.get_hourly_demand(station.station_id, hour_index)
                station.process_swap_demand(demand)
            
            station.charge_step()
            station.record_snapshot(minute)
            yield self.env.timeout(1)
            
    def start(self):
        if not self.started:
            for station in self.stations.values():
                self.env.process(self.station_process(station))
            self.started = True

    def run_until(self, minutes):
        self.start()
        self.env.run(until=minutes)

    def run(self):
        self.start()
        self.env.run(until=self.total_minutes)
        self.compile_results()
        return self.results

    def get_station_snapshot(self, sid):
        if sid in self.stations:
            s = self.stations[sid]
            return {
                'charged': len(s.charged_batteries),
                'charging': [b.timer for b in s.charging_batteries],
                'depleted': len(s.depleted_batteries)
            }
        return None
    
    def compile_results(self):
        for sid, station in self.stations.items():
            snapshots_df = pd.DataFrame(station.stats['minute_snapshots'])
            
            hourly_stats = snapshots_df.groupby('hour').agg({
                'charged': 'mean',
                'charging': 'mean',
                'depleted': 'mean'
            }).round(2)
            
            total_emergency = sum(station.stats['hourly_emergency_used'])
            avg_wait_time = sum(station.stats['hourly_wait_times']) / max(1, len(station.stats['hourly_wait_times']))
            
            self.results[sid] = {
                'name': station.name,
                'total_batteries': station.total_batteries,
                'num_chargers': station.num_chargers,
                'total_demand': sum(station.stats['hourly_demand']),
                'total_satisfied': sum(station.stats['hourly_satisfied']),
                'total_lost': sum(station.stats['hourly_lost']),
                'total_emergency_used': total_emergency,
                'avg_wait_time': round(avg_wait_time, 2),
                'lost_percentage': (sum(station.stats['hourly_lost']) / max(1, sum(station.stats['hourly_demand']))) * 100,
                'hourly_demand': station.stats['hourly_demand'],
                'hourly_satisfied': station.stats['hourly_satisfied'],
                'hourly_lost': station.stats['hourly_lost'],
                'hourly_emergency_used': station.stats['hourly_emergency_used'],
                'hourly_wait_times': station.stats['hourly_wait_times'],
                'hourly_lost_swap_count': station.stats['hourly_lost_swap_count'],
                'minute_snapshots': snapshots_df.to_dict('records'),
                'hourly_avg_states': hourly_stats.to_dict('index')
            }

    def get_day7_results_dict(self):
        # Re-implementation of KPI helpers on top of self.results
        total_lost_swap = 0
        total_demand = 0
        station_day7_avgs = []
        station_day7_utils = []
        
        for sid, data in self.results.items():
            # Day 7 Check
            if len(data['hourly_demand']) >= 168:
                day7_slice = slice(144, 168)
                
                # Lost Swaps
                total_lost_swap += sum(data['hourly_lost_swap_count'][day7_slice])
                total_demand += sum(data['hourly_demand'][day7_slice])
                
                # Wait Time
                waits = data['hourly_wait_times'][day7_slice]
                station_day7_avgs.append(sum(waits)/len(waits) if waits else 0)
                
                # Utilization
                snapCallback = [s['charger_utilization'] for s in data['minute_snapshots'] 
                               if 144*60 <= s['minute'] < 168*60 and 'charger_utilization' in s]
                if snapCallback:
                    station_day7_utils.append(sum(snapCallback)/len(snapCallback))

        avg_wait = sum(station_day7_avgs)/len(station_day7_avgs) if station_day7_avgs else 0
        lost_pct = (total_lost_swap / total_demand * 100) if total_demand > 0 else 0
        utilization = sum(station_day7_utils)/len(station_day7_utils) if station_day7_utils else 0
        
        # Simplified Cost calculation (can range from alpha/beta/gamma defined elsewhere)
        alpha, beta, gamma = 1000, 50, 200
        
        # Recalculate cost specifically for Day 7
        total_chargers = sum(s['chargers'] for s in self.station_configs)
        
        total_wait_mins_accum = 0
        total_lost_day7 = 0
        
        for sid, data in self.results.items():
            if len(data['hourly_demand']) >= 168:
                day7_d = data['hourly_demand'][144:168]
                day7_w = data['hourly_wait_times'][144:168]
                day7_l = data['hourly_lost_swap_count'][144:168]
                
                total_wait_mins_accum += sum(w * d for w, d in zip(day7_w, day7_d))
                total_lost_day7 += sum(day7_l)
        
        fixed_cost = alpha * total_chargers
        wait_cost = (beta * total_wait_mins_accum) / 24
        lost_cost = (gamma * total_lost_day7) / 24
        total_hourly_cost = fixed_cost + wait_cost + lost_cost
        
        return {
            'avg_wait': round(avg_wait, 2),
            'lost_swaps': round(lost_pct, 2),
            'idle_inventory': round(100 - utilization, 2),
            'utilization': round(utilization, 2),
            'cost': round(total_hourly_cost, 2)
        }
