import pandas as pd
import glob
import os
import re

# --- CONFIGURATION ---
OUTPUT_CSV_FILE = 'raw_dengue_cases.csv'
# The script looks in the current folder and the raw_excel_files subfolder
LOOK_IN = ['.', 'raw_excel_files']

def clean_state_name(state_name):
    """Standardizes state names for the model."""
    if not isinstance(state_name, str): return str(state_name)
    name = state_name.upper()
    if 'WP KUALA LUMPUR' in name: return 'kuala lumpur'
    if 'WP LABUAN' in name: return 'labuan'
    if 'WP PUTRAJAYA' in name: return 'putrajaya'
    if 'NEGERI SEMBILAN' in name: return 'negeri sembilan'
    if 'PULAU PINANG' in name: return 'pulau pinang'
    return state_name.replace('WP', '').strip().lower()

def extract_years_from_name(filename):
    """Finds any 4-digit numbers starting with 20 in the filename."""
    return re.findall(r'20\d{2}', filename)

def process_yearly_file(file_path, year):
    """Detects header and processes yearly files."""
    # Try different rows where the data might start (0 to 4)
    for skip in [0, 1, 2, 3, 4]:
        try:
            if file_path.lower().endswith('.csv'):
                df = pd.read_csv(file_path, skiprows=skip)
            else:
                df = pd.read_excel(file_path, header=skip)
            
            df.columns = [str(c).strip().upper() for c in df.columns]
            
            if 'MINGGU EPID' in df.columns:
                df_melted = df.melt(id_vars=['MINGGU EPID'], var_name='state', value_name='incidence')
                df_melted['year'] = int(year)
                df_melted.rename(columns={'MINGGU EPID': 'week'}, inplace=True)
                df_melted['state'] = df_melted['state'].apply(clean_state_name)
                # Filter out totals and non-states
                df_melted = df_melted[~df_melted['state'].isin(['malaysia', 'unnamed', 'total', 'jumlah'])]
                df_melted.dropna(subset=['week', 'incidence'], inplace=True)
                return df_melted[['state', 'year', 'week', 'incidence']]
        except:
            continue
    return None

def main():
    all_data = []
    
    # Search for CSV and XLSX files
    files = []
    for folder in LOOK_IN:
        files.extend(glob.glob(os.path.join(folder, "*.csv")))
        files.extend(glob.glob(os.path.join(folder, "*.xlsx")))
    
    print(f"Analyzing {len(files)} files...")

    for f in files:
        fname = os.path.basename(f)
        # Skip output and climate files
        if fname == OUTPUT_CSV_FILE or 'climate' in fname.lower(): 
            continue
        
        years_found = extract_years_from_name(fname)
        
        # 1. Handle the Spike/Modern File (e.g., 2018-2024 or monsoon_spikes)
        if "monsoon" in fname.lower() or "spike" in fname.lower() or "mons" in fname.lower():
            print(f"Reading modern/spike data: {fname}")
            try:
                df_spikes = pd.read_csv(f) if f.endswith('.csv') else pd.read_excel(f)
                # Ensure column names are standardized
                df_spikes.columns = [c.strip().lower() for c in df_spikes.columns]
                df_spikes['state'] = df_spikes['state'].apply(clean_state_name)
                all_data.append(df_spikes[['state', 'year', 'week', 'incidence']])
                print(f"  Successfully added {len(df_spikes)} rows from spike file.")
            except Exception as e:
                print(f"  Error reading spikes: {e}")
        
        # 2. Handle Yearly Files (One specific year found)
        elif len(years_found) == 1:
            year = years_found[0]
            print(f"Processing yearly file: {fname} (Year: {year})")
            res = process_yearly_file(f, year)
            if res is not None:
                all_data.append(res)
                print(f"  Successfully added {len(res)} rows for {year}.")
            else:
                print(f"  Warning: Could not extract data from {fname}")

    if not all_data:
        print("Error: No data found to combine.")
        return

    # 3. Combine and Save
    master_df = pd.concat(all_data, ignore_index=True)
    master_df = master_df.drop_duplicates(subset=['state', 'year', 'week'])
    master_df.to_csv(OUTPUT_CSV_FILE, index=False)
    
    print("\n" + "="*40)
    print("SUCCESS! DATA COMBINED")
    print(f"Total Rows: {len(master_df)}")
    print(f"Years Included: {sorted(master_df['year'].unique())}")
    print(f"Final Output: {OUTPUT_CSV_FILE}")
    print("="*40)

if __name__ == "__main__":
    main()