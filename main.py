import streamlit as st
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import os
from functions import get_competitions, get_teams, get_matches_id, get_event_data, plot_post_map, plot_shot_map, plot_heat_map, plot_stat_map

# Page Config
st.set_page_config(page_title="Shot Analysis", layout="wide")



st.title("Statsbomb Shot Analysis")

# Sidebar Filters
st.sidebar.header("Filters")

# 1. Competition
@st.cache_data
def load_competitions():
    return get_competitions()

cdf = load_competitions()

if cdf is None or cdf.empty:
    st.error("Could not fetch competitions. Check API credentials.")
    st.stop()

competitions = sorted(cdf['competition_name'].unique())
selected_competition = st.sidebar.selectbox("Select Competition", competitions)

# Filter seasons for selected competition
# Sort seasons descending (usually newest first is preferred)
seasons = sorted(cdf[cdf['competition_name'] == selected_competition]['season_name'].unique(), reverse=True)
selected_season = st.sidebar.selectbox("Select Season", seasons)

# Get IDs
if selected_competition and selected_season:
    comp_row = cdf[(cdf['competition_name'] == selected_competition) & (cdf['season_name'] == selected_season)].iloc[0]
    competition_id = comp_row['competition_id']
    season_id = comp_row['season_id']
else:
    st.stop()

# 2. Team
@st.cache_data
def load_teams(cid, sid):
    return get_teams(cid, sid)

teams = load_teams(competition_id, season_id)
if not teams:
    st.info("No teams found or API limit reached.")
else:
    selected_team = st.sidebar.selectbox("Select Team", teams)

    # 3. Data Fetching
    if 'events_data' not in st.session_state:
        st.session_state.events_data = None
    if 'current_team' not in st.session_state:
        st.session_state.current_team = None

    # Reset data if team changes (optional, but good practice to allow manual refresh)
    # Actually, let's just use a button to load/reload data to save API calls
    
    if st.sidebar.button("Load Team Data"):
        import time
        start_time = time.time()
        with st.spinner(f"Fetching data for {selected_team}... (This may take 1-2 minutes, please wait)"):
            mids = get_matches_id(competition_id, season_id, selected_team)
            if not mids:
                st.error("No matches found for this team.")
                st.session_state.events_data = None
            else:
                events = get_event_data(mids, selected_team)
                if events.empty:
                    st.error("No event data found.")
                    st.session_state.events_data = None
                else:
                    st.session_state.events_data = events
                    st.session_state.current_team = selected_team
                    elapsed_time = time.time() - start_time
                    st.success(f"Loaded {len(events)} events in {elapsed_time:.2f} seconds.")

    # 4. Player & Plotting
    if st.session_state.events_data is not None and st.session_state.current_team == selected_team:
        events = st.session_state.events_data
        
        # Player Selection
        players = sorted(events['player_name'].dropna().unique())
        selected_player = st.sidebar.selectbox("Select Player", players)
        
        # Filter Options
        st.sidebar.subheader("Plot Settings")
        play_patterns = sorted(events['play_pattern_name'].dropna().unique().tolist())
        default_patterns = ['Regular Play', 'From Throw In', 'From Free Kick', 'From Goal Kick', 'From Corner', 'From Keeper', 'From Kick Off', 'From Counter']
        default_patterns = [p for p in default_patterns if p in play_patterns]
        
        selected_patterns = st.sidebar.multiselect("Play Patterns", play_patterns, default=default_patterns)
        
        shot_types = sorted(events['shot_type_name'].dropna().unique().tolist())
        default_types = ['Open Play']
        default_types = [t for t in default_types if t in shot_types]
        
        selected_shot_types = st.sidebar.multiselect("Shot Types", shot_types, default=default_types)
        
        # Generate Plot
        if selected_player:
            st.subheader(f"Analysis for {selected_player}")
            
            # Check if there is data for selection
            player_data = events[
                (events['player_name'] == selected_player) &
                (events['play_pattern_name'].isin(selected_patterns)) &
                (events['shot_type_name'].isin(selected_shot_types))
            ]
            
            if player_data.empty:
                st.warning("No shots found for selected filters.")
            else:
                fig = plt.figure(figsize=(16, 12))
                gs = gridspec.GridSpec(2, 2, height_ratios=[1, 1])

                # Font Properties
                from matplotlib.font_manager import FontProperties
                
                # Assuming font files are in the same directory as main.py
                font_path_title = "MontserratAlternates-Bold.ttf" 
                font_path_text = "NotoSans_Condensed-Regular.ttf"
                
                try:
                    title_font = FontProperties(fname=font_path_title)
                    text_font = FontProperties(fname=font_path_text)
                except:
                    # Fallback if fonts not found (though they were found in search)
                    title_font = FontProperties(weight='bold')
                    text_font = FontProperties(weight='normal')
                    st.warning("Custom fonts not found, using defaults.")

                # Main Title and Subtitle with Custom Fonts
                fig.text(0.05, 0.97, selected_player, fontsize=25, fontproperties=title_font, ha='left', va='top')
                fig.text(0.05, 0.93, f"Shot Analysis, in {selected_competition} {selected_season}", fontsize=16, fontproperties=text_font, ha='left', va='top')

                # Top: Post Map
                ax1 = fig.add_subplot(gs[0, :])
                try:
                    plot_post_map(ax1, events, selected_player, selected_patterns, selected_shot_types)
                    ax1.set_title("Post Map", fontsize=14, fontproperties=title_font)
                    # Apply text font to ticks if needed
                    for label in ax1.get_xticklabels() + ax1.get_yticklabels():
                        label.set_fontproperties(text_font)
                except Exception as e:
                    ax1.text(0.5, 0.5, f"Error plotting post map: {e}", ha='center', fontproperties=text_font)

                # Bottom Left: Shot Map
                ax2 = fig.add_subplot(gs[1, 0])
                try:
                    plot_shot_map(ax2, events, selected_player, selected_patterns, selected_shot_types)
                    ax2.set_title("Shot Map", fontsize=14, fontproperties=title_font)
                    for label in ax2.get_xticklabels() + ax2.get_yticklabels():
                        label.set_fontproperties(text_font)
                except Exception as e:
                    ax2.text(0.5, 0.5, f"Error plotting shot map: {e}", ha='center', fontproperties=text_font)

                # Bottom Right: Stat Map
                ax3 = fig.add_subplot(gs[1, 1])
                try:
                    plot_stat_map(ax3, events, selected_player, selected_patterns, selected_shot_types)
                    ax3.set_title("Stat Map", fontsize=14, fontproperties=title_font)
                except Exception as e:
                    ax3.text(0.5, 0.5, f"Error plotting stat map: {e}", ha='center', fontproperties=text_font)

                plt.tight_layout(rect=[0, 0, 1, 0.9])
                st.pyplot(fig)

                # Heat Map (Separate)
                st.subheader("Heat Map")
                fig2 = plt.figure(figsize=(10, 8))
                ax_heat = fig2.add_subplot(1, 1, 1)
                try:
                    plot_heat_map(ax_heat, events, selected_player, selected_patterns, selected_shot_types)
                    ax_heat.set_title(f"Heat Map - {selected_player}", fontsize=14, fontproperties=title_font)
                    for label in ax_heat.get_xticklabels() + ax_heat.get_yticklabels():
                        label.set_fontproperties(text_font)
                except Exception as e:
                    ax_heat.text(0.5, 0.5, f"Error plotting heat map: {e}", ha='center', fontproperties=text_font)
                
                st.pyplot(fig2)
