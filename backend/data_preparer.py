import pandas as pd
import glob
import os
import re

# --- CONFIGURATION ---
OUTPUT_CSV_FILE = 'raw_dengue_cases.csv'
LOOK_IN = ['.', 'raw_excel_files'] # Looks in current folder and subfolder
FINAL_COLUMNS = ['state', 'year', 'week', 'incidence']

def clean_state_name(state_name):
    if not isinstance(state_name, str): return str(state_name)
    name = state_name.upper()
    if 'WP KUALA LUMPUR' in name: return 'kuala lumpur'
    if 'WP LABUAN' in name: return 'labuan'
    if 'WP PUTRAJAYA' in name: return 'putrajaya'
    if 'NEGERI SEMBILAN' in name: return 'negeri sembilan'
    if 'PULAU PINANG' in name: return 'pulau pinang'
    return state_name.replace('WP', '').strip().lower()

def extract_years_from_name(filename):
    # Finds any 4-digit number starting with 20, even if stuck to letters (like 2013bilangan)
    return re.findall(r'20\d{2}', filename)

def process_file(file_path, year):
    # Try different headers (some files have more title rows than others)
    for skip in [2, 3, 0, 1, 4]:
        try:
            # Handle both .csv and .xlsx versions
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
                df_melted = df_melted[~df_melted['state'].isin(['malaysia', 'unnamed', 'total', 'jumlah'])]
                df_melted.dropna(subset=['week', 'incidence'], inplace=True)
                return df_melted[FINAL_COLUMNS]
        except:
            continue
    return None

def main():
    all_data = []
    files = []
    for folder in LOOK_IN:
        if os.path.exists(folder):
            files.extend(glob.glob(os.path.join(folder, "*.csv")))
            files.extend(glob.glob(os.path.join(folder, "*.xlsx")))

    print(f"Checking {len(files)} files...")

    for f in files:
        fname = os.path.basename(f)
        if fname == OUTPUT_CSV_FILE or 'climate' in fname.lower(): continue
        
        years_found = extract_years_from_name(fname)
        
        # FIX: Check for the 2018-2024 Spike file first
        if "mons" in fname.lower() or "spike" in fname.lower() or len(years_found) > 1:
            print(f"Found modern data file: {fname}")
            try:
                # This file is usually a standard CSV/Excel format
                df_spikes = pd.read_csv(f) if f.lower().endswith('.csv') else pd.read_excel(f)
                df_spikes.columns = [c.strip().lower() for c in df_spikes.columns]
                df_spikes['state'] = df_spikes['state'].apply(clean_state_name)
                all_data.append(df_spikes[FINAL_COLUMNS])
                print(f"  Successfully added Spike Data (2018-2024)")
            except Exception as e:
                print(f"  Error reading spikes: {e}")
        
        # Handle the yearly 2010-2017 files
        elif len(years_found) == 1:
            print(f"Processing yearly file: {fname} (Year: {years_found[0]})")
            res = process_file(f, years_found[0])
            if res is not None:
                all_data.append(res)
                print(f"  Success: Extracted {len(res)} rows.")

    if not all_data:
        print("Error: No data found.")
        return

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