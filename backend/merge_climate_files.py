import pandas as pd
import os

def merge_climate_only():
    print("--- Starting Climate Data Merge ---")
    
    # 1. Load files
    try:
        df_old = pd.read_csv('climate new.csv')
        df_new = pd.read_csv('climate_2018_2024.csv')
    except FileNotFoundError:
        print("Error: Missing CSV files. Check your folder.")
        return

    # 2. Clean Columns
    for df in [df_old, df_new]:
        df.columns = df.columns.str.lower().str.strip()
        df.rename(columns={
            'mean temp (°c)': 'temp',
            'mean humidity (%)': 'humidity',
            'total rainfall (mm)': 'rainfall',
            'avg. wind speed (m/s)': 'wind_speed'
        }, inplace=True)

    # 3. Merge, Deduplicate, Sort
    df_final = pd.concat([df_old, df_new], ignore_index=True)
    df_final.drop_duplicates(subset=['state', 'year', 'month'], inplace=True)
    df_final.sort_values(by=['state', 'year', 'month'], inplace=True)

    # 4. Save
    df_final.to_csv('climate new.csv', index=False)
    print(f"SUCCESS! climate new.csv now has {len(df_final)} rows (2010-2024).")

if __name__ == "__main__":
    merge_climate_only()