import pandas as pd
import requests
import os
import streamlit as st
import matplotlib.pyplot as plt
from mplsoccer import VerticalPitch
from matplotlib.lines import Line2D
from matplotlib.colors import LinearSegmentedColormap

def get_credentials(username=None, password=None):
    """
    Retrieve credentials from arguments, Streamlit secrets, or environment variables.
    """
    if username and password:
        return username, password
    
    # Try Streamlit secrets
    try:
        return st.secrets["statsbomb"]["username"], st.secrets["statsbomb"]["password"]
    except (FileNotFoundError, KeyError):
        pass

    # Fallback to environment variables
    return os.environ.get("STATSBOMB_USERNAME"), os.environ.get("STATSBOMB_PASSWORD")

def get_competitions(username=None, password=None):
    url = "https://data.statsbombservices.com/api/v4/competitions"
    
    username, password = get_credentials(username, password)
    
    if username and password:
        response = requests.get(url, auth=(username, password))
    else:
        response = requests.get(url)
    
    if response.status_code != 200:
        print(f"Error {response.status_code}: {response.text}")
        return None
    
    try:
        data = response.json()
    except ValueError:
        print(f"Error decoding JSON. Response text: {response.text}")
        return None
        
    cdf = pd.DataFrame(data)
    cdf = cdf[cdf['competition_name'].isin(['1. Bundesliga', 'La Liga', 'Premier League', 'Serie A', 'Ligue 1'])]
    cdf = cdf[['competition_id', 'season_id', 'country_name', 'competition_name', 'season_name']].reset_index(drop=True)
    
    return cdf

def get_matches_id(competition_id, season_id, team_name, username=None, password=None):
    url = f"https://data.statsbombservices.com/api/v6/competitions/{competition_id}/seasons/{season_id}/matches"

    username, password = get_credentials(username, password)

    if username and password:
        response = requests.get(url, auth=(username, password))
    else:
        response = requests.get(url)

    if response.status_code != 200:
        print(f"Error {response.status_code}: {response.text}")
        return None
    
    try:
        data = response.json()
    except ValueError:
        print(f"Error decoding JSON. Response text: {response.text}")
        return None
    
    mdf = pd.DataFrame(data)
    mdf = mdf[['match_id', 'home_team', 'away_team', 'collection_status']]
    # We use .apply(pd.Series) to expand the dictionary keys into columns
    home_split = mdf['home_team'].apply(pd.Series)
    away_split = mdf['away_team'].apply(pd.Series)

    # Concatenate the new columns back to the original dataframe
    # axis=1 means we are adding columns, not rows
    mdf = pd.concat([mdf, home_split, away_split], axis=1)

    # Drop the original combined columns
    mdf = mdf.drop(columns=['home_team', 'away_team'])
    mdf = mdf[['home_team_name', 'away_team_name', 'match_id', 'collection_status']]
    mdf = mdf[(mdf['home_team_name'] == team_name) | (mdf['away_team_name'] == team_name)]
    mdf = mdf[(mdf['collection_status'] == 'Complete')].reset_index(drop=True)

    mids = mdf['match_id'].tolist()
    
    return mids

def get_teams(competition_id, season_id):
    url = f"https://data.statsbombservices.com/api/v6/competitions/{competition_id}/seasons/{season_id}/matches"
    username, password = get_credentials()

    if username and password:
        response = requests.get(url, auth=(username, password))
    else:
        response = requests.get(url)

    if response.status_code != 200:
        return []
    
    try:
        data = response.json()
    except ValueError:
        return []
    
    teams = set()
    for match in data:
        if 'home_team' in match:
            teams.add(match['home_team']['home_team_name'])
        if 'away_team' in match:
            teams.add(match['away_team']['away_team_name'])
            
    return sorted(list(teams))

def get_event_data(mids, team_name):
    all_events = [] 
    
    def split_columns(df):
        # Identify columns containing dictionaries
        cols_to_split = []
        for col in df.columns:
            # Check for dicts in the first non-NA value
            non_na = df[col].dropna()
            if not non_na.empty and isinstance(non_na.iloc[0], dict):
                cols_to_split.append(col)

        # Split them
        for col in cols_to_split:
            expanded = df[col].apply(pd.Series)
            expanded = expanded.add_prefix(f'{col}_')
            df = pd.concat([df, expanded], axis=1).drop(columns=[col])
        return df

    for mid in mids:
        url = f'https://data.statsbomb.com/api/v8/events/{mid}'
        username, password = get_credentials()

        if username and password:
            response = requests.get(url, auth=(username, password))
        else:
            response = requests.get(url)

        if response.status_code != 200:
            print(f"Error {response.status_code} for match {mid}")
            continue
        
        try:
            data = response.json()
        except ValueError:
            print(f"Error decoding JSON for match {mid}")
            continue

        event_df = pd.DataFrame(data)
        
        if 'shot' in event_df.columns:
            event_df = event_df[event_df['shot'].notna()].copy()
        else:
            continue

        # --- FIRST SPLIT ---
        # Expands 'shot', 'team', 'player', etc.
        event_df = split_columns(event_df)

        # Filter for team (now 'team_name' should exist)
        if 'team_name' in event_df.columns:
            event_df = event_df[event_df['team_name'] == team_name]
            
        # --- SECOND SPLIT ---
        # Sometimes unpacking 'shot' reveals new dict columns or deeper structures
        event_df = split_columns(event_df)

        # Select target columns
        target_cols = [
            'team_name', 'player_name', 'position_name', 'location',
            'shot_end_location', 'shot_statsbomb_xg', 
            'shot_gk_save_difficulty_xg', 'play_pattern_name', 'shot_type_name',
            'shot_technique_name', 'shot_outcome_name', 'shot_body_part_name'
        ]
        
        # Keep only the target columns that actually exist to avoid errors
        found_cols = [c for c in target_cols if c in event_df.columns]
        event_df = event_df[found_cols]

        all_events.append(event_df)

    if not all_events:
        return pd.DataFrame()

    final_events = pd.concat(all_events, ignore_index=True)
    return final_events

def plot_post_map(ax, events, player_name, play_pattern, shot_type):
    # Filter events
    shots = events[(events['player_name'] == player_name) & 
                    (events['play_pattern_name'].isin(play_pattern)) & 
                    (events['shot_type_name'].isin(shot_type))
                    ].copy()
    shots = shots[shots['shot_end_location'].apply(len) == 3]
    
    # Helper function for colors
    def get_color(outcome):
        if outcome == 'Goal':
            return 'green'
        elif outcome == 'Saved':
            return 'blue'
        elif outcome == 'Off T':
            return 'red'
        else:
            return 'red'

    colors = shots['shot_outcome_name'].apply(get_color).tolist()
    # print(shots.shot_outcome_name.value_counts())
    sizes = 50 + (500 * shots['shot_gk_save_difficulty_xg'])
    
    ax.scatter(shots['shot_end_location'].apply(lambda x: x[1]), 
                shots['shot_end_location'].apply(lambda x: x[2]),
                s=sizes, 
                c=colors, 
                edgecolors='black', 
                alpha=0.7,
                zorder=10)

    ax.plot([36, 36, 44, 44], [0, 2.67, 2.67, 0], color='black', zorder=5, linewidth=7.5, solid_capstyle='round', solid_joinstyle='round')
    ax.plot([35, 45], [0, 0], color='#050505', zorder=5, linewidth=5, solid_capstyle='round')

    ax.plot([36, 44], [2.67/5, 2.67/5], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36, 44], [2*2.67/5, 2*2.67/5], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36, 44], [3*2.67/5, 3*2.67/5], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36, 44], [4*2.67/5, 4*2.67/5], color='#808080', linewidth=2.5, alpha=0.5)

    ax.plot([36+1, 36+1], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+2, 36+2], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+3, 36+3], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+4, 36+4], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+5, 36+5], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+6, 36+6], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)
    ax.plot([36+7, 36+7], [0, 2.67], color='#808080', linewidth=2.5, alpha=0.5)

    ax.set_xlim(35, 45)
    ax.set_ylim(-1, 3)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])

    ax.set_aspect('equal')

    return ax

def plot_shot_map(ax, events, player_name, play_pattern, shot_type):
    pitch = VerticalPitch(pitch_type='statsbomb', half=True)
    pitch.draw(ax=ax)

    # Filter events
    shots = events[(events['player_name'] == player_name) & 
                    (events['play_pattern_name'].isin(play_pattern)) & 
                    (events['shot_type_name'].isin(shot_type))
                    ].copy()
    
    # Helper function for colors
    def get_color(outcome):
        if outcome == 'Goal':
            return 'green'
        elif outcome == 'Saved':
            return 'blue'
        elif outcome == 'Off T':
            return 'red'
        else:
            return 'red'

    colors = shots['shot_outcome_name'].apply(get_color).tolist()
    sizes = 50 + (500 * shots['shot_statsbomb_xg'])
    
    pitch.scatter(shots['location'].apply(lambda x: x[0]), 
                shots['location'].apply(lambda x: x[1]),
                s=sizes, 
                c=colors, 
                edgecolors='black', 
                alpha=0.7, 
                ax=ax)
    
    # --- 1. Color Legend (Left) ---
    legend_elements_color = [
        Line2D([0], [0], marker='o', color='w', label='Goal',
               markerfacecolor='green', markeredgecolor='black', markersize=10),
        Line2D([0], [0], marker='o', color='w', label='Saved',
               markerfacecolor='blue', markeredgecolor='black', markersize=10),
        Line2D([0], [0], marker='o', color='w', label='Off Target/Blocked',
               markerfacecolor='red', markeredgecolor='black', markersize=10)
    ]
    
    # Add first legend
    legend_color = ax.legend(handles=legend_elements_color, loc='lower left', 
                             title='Outcome', framealpha=0.9)
    
    # --- 2. Size Legend (Right) ---
    xg_values = [0.1, 0.3, 0.5]
    legend_elements_size = [
        Line2D([0], [0], marker='o', color='w', label=f'{xg} xG',
               markerfacecolor='white', markeredgecolor='black', 
               markersize=((50 + (500 * xg))**0.5)) # Convert area to diameter
        for xg in xg_values
    ]
    
    # Add second legend
    ax.legend(handles=legend_elements_size, loc='lower right', 
              title='Shot Quality (xG)', framealpha=0.9, labelspacing=1.5)
    
    # Manually add the first legend back
    ax.add_artist(legend_color)

    return ax

import matplotlib.font_manager as fm
import matplotlib.patches as patches

def plot_stat_map(ax, events, player_name, play_pattern, shot_type):
    # Filter events
    shots = events[(events['player_name'] == player_name) & 
                    (events['play_pattern_name'].isin(play_pattern)) & 
                    (events['shot_type_name'].isin(shot_type))
                    ].copy()
    goals = shots[shots['shot_outcome_name'] == 'Goal']
    
    # Calculate Statistics
    total_shots = len(shots)
    goals_scored = len(goals)
    # Handle division by zero if needed
    shot_success_rate = round((goals_scored / total_shots) * 100, 0) if total_shots > 0 else 0
    expected_goals = round(shots['shot_statsbomb_xg'].sum(), 2)
    expected_goals_on_target = round(shots['shot_gk_save_difficulty_xg'].sum(), 2)
    
    # --- Plotting ---
    
    # 1. Setup Fonts
    # Adjust paths if necessary, using the directory you listed
    bold_font_path = 'MontserratAlternates-Bold.ttf'
    regular_font_path = 'NotoSans_Condensed-Regular.ttf'
    
    font_bold = fm.FontProperties(fname=bold_font_path)
    font_regular = fm.FontProperties(fname=regular_font_path)
    
    # 2. visual setup
    ax.axis('off')
    
    # 3. Define the stats to loop through
    stats_list = [
        (str(total_shots), "Total Shots"),
        (str(goals_scored), "Goals Scored"),
        (f"{int(shot_success_rate)}%", "Shot Success Rate"),
        (f"{expected_goals:.2f}", "Expected Goals"),
        (f"{expected_goals_on_target:.2f}", "Expected Goals on Target")
    ]
    
    # 4. Loop and Plot
    start_y = 0.85
    step = 0.18 # Spacing between items
    
    for i, (value, label) in enumerate(stats_list):
        current_y = start_y - (i * step)
        
        # Optional: Add alternating background rectangles like in the image
        if i % 2 != 0:
            # Create a rectangle (x, y, width, height)
            # transform=ax.transAxes ensures it spans the whole axis 0-1
            rect = patches.Rectangle((0, current_y - 0.08), 1, 0.16, 
                                   linewidth=0, facecolor='#f5f5f5', 
                                   transform=ax.transAxes, zorder=0)
            ax.add_patch(rect)
            
        # The Value (Bold, Larger)
        ax.text(0.5, current_y + 0.01, value, 
                fontproperties=font_bold, fontsize=20, 
                ha='center', va='bottom', color='black', transform=ax.transAxes)
        
        # The Label (Regular, Smaller)
        ax.text(0.5, current_y - 0.01, label, 
                fontproperties=font_regular, fontsize=10,
                ha='center', va='top', color='#555555', transform=ax.transAxes)
        
    return ax

def plot_heat_map(ax, events, player_name, play_pattern, shot_type):
    pitch = VerticalPitch(pitch_type='statsbomb', line_color='black', line_zorder=5, half=True)
    pitch.draw(ax=ax)

    # Filter events
    shots = events[(events['player_name'] == player_name) & 
                    (events['play_pattern_name'].isin(play_pattern)) & 
                    (events['shot_type_name'].isin(shot_type))
                    ].copy()

    shot_locations_x = shots['location'].apply(lambda x: x[0])
    shot_locations_y = shots['location'].apply(lambda x: x[1])

    bin_statistic = pitch.bin_statistic(shot_locations_x, shot_locations_y, statistic='count', bins=(20, 24))
    
    cmap = LinearSegmentedColormap.from_list('custom_cmap', ['white', 'orange', 'red'])
    pitch.heatmap(bin_statistic, ax=ax, cmap=cmap, edgecolors='#f5f5f5')

    return ax