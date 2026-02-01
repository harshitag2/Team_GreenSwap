
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point, MultiPoint
from shapely.ops import voronoi_diagram
import json
import numpy as np

def generate_voronoi_polygons(stations, boundary_gdf, pois_gdf=None):
    """
    Generates Voronoi polygons for the given stations, clipped to the Delhi boundary.
    Also calculates Demand Index based on POI density if pois_gdf is provided.
    
    Args:
        stations (list): List of station dicts
        boundary_gdf (GeoDataFrame): The boundary polygon
        pois_gdf (GeoDataFrame): POI data
        
    Returns:
        dict: GeoJSON feature collection
    """
    try:
        # 1. Prepare Boundary
        target_crs = "EPSG:32643"
        delhi_projected = boundary_gdf.to_crs(target_crs)
        delhi_projected['geometry'] = delhi_projected.geometry.buffer(0)
        
        # 2. Convert Stations to GeoDataFrame
        station_data = []
        for s in stations:
            station_data.append({
                'id': s['id'],
                'name': s['name'],
                'geometry': Point(s['lon'], s['lat']) 
            })
            
        stations_gdf = gpd.GeoDataFrame(station_data, crs="EPSG:4326")
        
        # 3. Project stations to same CRS
        stations_projected = stations_gdf.to_crs(target_crs)
        
        # 4. Generate Voronoi Polygons
        boundary_shape = delhi_projected.unary_union
        envelope = boundary_shape.envelope.buffer(20000)
        
        points_multi = MultiPoint(stations_projected.geometry.tolist())
        voronoi_regions = voronoi_diagram(points_multi, envelope=envelope)
        
        # 5. Assign Polygons back to Stations
        voronoi_polys = []
        for poly in voronoi_regions.geoms:
            voronoi_polys.append(poly)
            
        voronoi_gdf = gpd.GeoDataFrame(geometry=voronoi_polys, crs=target_crs)
        
        # Spatial join to match station ID to polygon
        station_to_poly = gpd.sjoin(voronoi_gdf, stations_projected, how="inner", predicate="contains")
        
        if 'index_right' in station_to_poly.columns:
            station_to_poly = station_to_poly.drop(columns=['index_right'])
        
        # 6. Clip to Delhi Boundary
        final_polygons = gpd.overlay(station_to_poly, delhi_projected, how='intersection')
        
        # 7. Spatial Join with POIs
        if pois_gdf is not None and not pois_gdf.empty:
            final_polygons['poly_id'] = final_polygons.index
            
            # Ensure POIs are in same CRS
            if pois_gdf.crs != target_crs:
                pois_gdf = pois_gdf.to_crs(target_crs)
                
            joined = gpd.sjoin(pois_gdf, final_polygons, how='inner', predicate='within')
            
            # Calculate Area (Square km)
            final_polygons['area_km2'] = final_polygons.geometry.area / 1_000_000
            
            # Count POIs
            counts = joined.groupby(['poly_id', 'category']).size().unstack(fill_value=0)
            final_polygons = final_polygons.join(counts)
            
            # Fill missing
            cols = ['Shopping', 'Hospital', 'Restaurant', 'Office', 'Education', 'Residential']
            for c in cols:
                if c not in final_polygons:
                    final_polygons[c] = 0
                else:
                    final_polygons[c] = final_polygons[c].fillna(0)
            
            # Weighted Index
            final_polygons['demand_index'] = (
                0.784 * (final_polygons['Shopping'] / final_polygons['area_km2']) +
                0.780 * (final_polygons['Hospital'] / final_polygons['area_km2']) +
                0.743 * (final_polygons['Restaurant'] / final_polygons['area_km2']) +
                0.661 * (final_polygons['Office'] / final_polygons['area_km2']) +
                0.641 * (final_polygons['Education'] / final_polygons['area_km2']) +
                0.562 * (final_polygons['Residential'] / final_polygons['area_km2'])
            )
            
            # Map Index back to Station Objects
            index_map = final_polygons.set_index('id')['demand_index'].to_dict()
            for s in stations:
                sid = s['id']
                s['demand_index'] = float(index_map.get(sid, 0.0))
        else:
            final_polygons['demand_index'] = 0.0
            for s in stations:
                s['demand_index'] = 0.0
        
        # 8. Reproject back to WGS84
        final_polygons_wgs84 = final_polygons.to_crs("EPSG:4326")
        
        return json.loads(final_polygons_wgs84.to_json())

    except Exception as e:
        print(f"Error generating polygons: {str(e)}")
        # In production, use proper logging
        return None

def redistribute_scenario_demand(base_stations, boundary_gdf, pois_gdf, new_station_payload=None, disabled_ids=None):
    """
    Pure function to redistribute demand.
    """
    if disabled_ids is None: disabled_ids = []
    
    try:
        # 1. Generate Baseline
        old_geojson = generate_voronoi_polygons(base_stations, boundary_gdf, pois_gdf)
        if not old_geojson: return None
        
        old_features = {f['properties']['id']: f for f in old_geojson['features']}
        old_areas = {f['properties']['id']: f['properties'].get('area_km2', 0) for f in old_geojson['features']}
        old_demand = {f['properties']['id']: f['properties'].get('demand_index', 0) for f in old_geojson['features']}
        
        # 2. Prepare New Station List
        new_stations = [s.copy() for s in base_stations if s['id'] not in disabled_ids]
        if new_station_payload:
            new_stations.append(new_station_payload)
        
        # 3. Generate Scenario
        new_geojson = generate_voronoi_polygons(new_stations, boundary_gdf, pois_gdf)
        if not new_geojson: return None
        
        new_features = {f['properties']['id']: f for f in new_geojson['features']}
        
        # 4. Identify Affected
        affected_ids = []
        if new_station_payload:
            new_id = new_station_payload['id']
            affected_ids.append(new_id)
        else:
            new_id = None
        
        for sid, feat in new_features.items():
            if sid == new_id: continue
            old_area = old_areas.get(sid, 0)
            new_area = feat['properties'].get('area_km2', 0)
            if abs(new_area - old_area) > 0.01:
                affected_ids.append(sid)
        
        # 5. Conservation Target
        total_demand_target = 0.0
        for sid in affected_ids:
            if sid == new_id: continue
            total_demand_target += old_demand.get(sid, 0)
        for dis_id in disabled_ids:
             total_demand_target += old_demand.get(dis_id, 0)
            
        # 6. Redistribute
        affected_stats = {}
        total_area_affected = 0.0
        total_poi_score_affected = 0.0
        
        for sid in affected_ids:
            feat = new_features[sid]
            area = feat['properties'].get('area_km2', 0)
            poi_value = feat['properties'].get('demand_index', 0) * area
            
            affected_stats[sid] = {'area': area, 'poi_value': poi_value}
            total_area_affected += area
            total_poi_score_affected += poi_value
            
        redistributed_demand = {}
        impact_summary = {'total_redistributed': total_demand_target, 'details': []}
        
        if total_area_affected == 0: total_area_affected = 1.0
        if total_poi_score_affected == 0: total_poi_score_affected = 1.0
        
        sum_normalized_weights = 0.0
        temp_weights = {}

        for sid in affected_ids:
            s_data = affected_stats[sid]
            norm_area = s_data['area'] / total_area_affected
            norm_poi = s_data['poi_value'] / total_poi_score_affected
            raw_weight = (0.5 * norm_area) + (0.5 * norm_poi)
            temp_weights[sid] = raw_weight
            sum_normalized_weights += raw_weight
            
        for sid in affected_ids:
            w = temp_weights[sid]
            final_demand = (w / sum_normalized_weights) * total_demand_target
            redistributed_demand[sid] = final_demand
            
            old_val = old_demand.get(sid, 0)
            delta = final_demand - old_val
            impact_summary['details'].append({
                'id': sid,
                'name': new_features[sid]['properties'].get('name', 'Unknown'),
                'old': old_val,
                'new': final_demand,
                'delta': delta
            })
            new_features[sid]['properties']['demand_index'] = final_demand
            
        updated_features = list(new_features.values())
        return {
            "type": "FeatureCollection",
            "features": updated_features,
            "impact": impact_summary
        }

    except Exception as e:
        print(f"Error in redistribution: {str(e)}")
        return None
