import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import MinMaxScaler
from sklearn.metrics import mean_squared_error, mean_absolute_error, accuracy_score
import joblib
import numpy as np
import os

# --- 1. CONFIGURATION ---

DENGUE_FILE = 'raw_dengue_cases.csv' 
CLIMATE_FILE = 'climate new.csv'
MODEL_OUTPUT_PATH = 'dengue_rf_model.joblib'
SCALER_OUTPUT_PATH = 'scaler.joblib' 
LAG_PERIODS = [1, 2, 4] 
CLIMATE_COLS = ['temp', 'humidity', 'rainfall']
TARGET = 'incidence' 

# --- 2. DATA PREPARATION AND FEATURE ENGINEERING ---

def prepare_data():
    """Loads, merges, cleans, and engineers features for the model."""
    print("--- Starting Data Preparation ---")
    
    # Load Data
    try:
        df_dengue = pd.read_csv(DENGUE_FILE)
        df_climate = pd.read_csv(CLIMATE_FILE)
    except FileNotFoundError as e:
        print(f"!!! CRITICAL ERROR: Data file not found. Check names and path. ({e})")
        return None, None, None

    # --- Dengue Data Processing ---
    df_dengue['state'] = df_dengue['state'].str.lower()
    
    # Coerce non-numeric entries (like "Grand Total") to NaN
    df_dengue['year'] = pd.to_numeric(df_dengue['year'], errors='coerce')
    df_dengue['week'] = pd.to_numeric(df_dengue['week'], errors='coerce')
    df_dengue[TARGET] = pd.to_numeric(df_dengue[TARGET], errors='coerce')
    
    # Drop rows that contain NaN in the critical columns
    df_dengue.dropna(subset=['year', 'week', TARGET, 'state'], inplace=True)
    
    # 🛑 CRITICAL FIX: Reset index BEFORE resampling/groupby
    # This solves the current IndexError caused by index fragmentation.
    df_dengue.reset_index(drop=True, inplace=True) 

    # Convert year/week back to integer
    df_dengue['year'] = df_dengue['year'].astype(int)
    df_dengue['week'] = df_dengue['week'].astype(int)

    # Convert WEEKLY dengue to MONTHLY
    df_dengue['date'] = pd.to_datetime(
        df_dengue['year'].astype(str) + '-' + df_dengue['week'].astype(str) + '-1', 
        format='%Y-%W-%w'
    )
    
    monthly_dengue = df_dengue.groupby('state').resample('MS', on='date').agg(
        {TARGET: 'sum'}
    ).reset_index()
    monthly_dengue['year'] = monthly_dengue['date'].dt.year
    monthly_dengue['month'] = monthly_dengue['date'].dt.month

    # --- Climate Data Processing ---
    df_climate.columns = df_climate.columns.str.lower().str.strip()
    df_climate.rename(columns={
        'mean temp (°c)': 'temp',
        'mean humidity (%)': 'humidity',
        'total rainfall (mm)': 'rainfall',
    }, inplace=True)
    df_climate['state'] = df_climate['state'].str.lower()
    
    # Coerce columns to numeric
    for col in CLIMATE_COLS + ['year', 'month']:
        df_climate[col] = pd.to_numeric(df_climate[col], errors='coerce')
    df_climate.dropna(subset=CLIMATE_COLS + ['year', 'month', 'state'], inplace=True)

    # Aggregate Climate Data
    monthly_climate = df_climate.groupby(['state', 'year', 'month']).agg({
        'temp': 'mean', 'humidity': 'mean', 'rainfall': 'mean' 
    }).reset_index()

    # --- Merging and Finalizing Data ---
    df_merged = pd.merge(
        monthly_dengue,
        monthly_climate,
        on=['state', 'year', 'month'],
        how='inner'
    )
    df_merged = df_merged.sort_values(by=['state', 'date'])
    
    df_merged.reset_index(drop=True, inplace=True) 

    # Feature Engineering: Lagged Features
    for lag in LAG_PERIODS:
        df_merged[f'Dengue_Lag_{lag}'] = df_merged.groupby('state')[TARGET].shift(lag)

    # Handling Missing Data: Drop NaNs from lags
    df_merged[CLIMATE_COLS] = df_merged.groupby('state')[CLIMATE_COLS].ffill()
    df_merged.dropna(inplace=True) 
    
    df_merged.reset_index(drop=True, inplace=True) 

    # Feature Selection
    LAG_FEATURES = [f'Dengue_Lag_{lag}' for lag in LAG_PERIODS]
    FEATURES = CLIMATE_COLS + LAG_FEATURES + ['month', 'year']
    
    df_final = df_merged[FEATURES + [TARGET]].copy()

    print(f"Final Data shape after cleaning: {df_final.shape}")
    print(f"Features used: {FEATURES}")
    print("--- Data Preparation Complete ---")
    return df_final, FEATURES, TARGET

# --- 3. MODEL TRAINING AND EVALUATION ---

def train_model(df_final, FEATURES, TARGET):
    """Scales data, trains a Random Forest model, and evaluates performance."""
    print("\n--- Starting Model Training ---")
    
    # Time Series Split 
    split_point = int(len(df_final) * 0.90)
    
    # FIX: Convert to NumPy arrays for stable slicing
    X_array = df_final[FEATURES].values 
    y_array = df_final[TARGET].values
    
    # Slicing the data using clean NumPy arrays
    X_train_raw, X_test_raw = X_array[:split_point], X_array[split_point:]
    y_train, y_test = y_array[:split_point], y_array[split_point:]

    # Scaling Numerical Features (Climate and Lag features)
    numerical_cols = CLIMATE_COLS + [f'Dengue_Lag_{lag}' for lag in LAG_PERIODS]
    scale_indices = [FEATURES.index(col) for col in numerical_cols if col in FEATURES]

    scaler = MinMaxScaler()
    
    X_train_scaled = X_train_raw.copy()
    X_test_scaled = X_test_raw.copy()
    
    # Fit and transform ONLY the columns that need scaling
    X_train_scaled[:, scale_indices] = scaler.fit_transform(X_train_raw[:, scale_indices])
    X_test_scaled[:, scale_indices] = scaler.transform(X_test_raw[:, scale_indices])
    
    # Initialize and Train Model
    model = RandomForestRegressor(n_estimators=100, random_state=42, n_jobs=-1)
    model.fit(X_train_scaled, y_train)

    # Evaluation
    y_pred = model.predict(X_test_scaled)
    y_pred = np.maximum(0, y_pred).round().astype(int) 

    mse = mean_squared_error(y_test, y_pred)
    mae = mean_absolute_error(y_test, y_pred)
    
    # --- Classification Accuracy Calculation ---
    # 1. Define Actual Classes (1=High Risk, 0=Low Risk)
    y_true_class = (y_test > 0).astype(int)
    
    # 2. Define Predicted Classes
    y_pred_class = (y_pred > 0).astype(int)
    
    # 3. Calculate Accuracy
    accuracy = accuracy_score(y_true_class, y_pred_class)
    
    print(f"\nTest Set Evaluation:")
    print(f"  Mean Squared Error (MSE): {mse:.2f}")
    print(f"  Mean Absolute Error (MAE): {mae:.2f}")
    
    # Print the new metric
    print(f"  Classification Accuracy: {accuracy:.2f} (Incidence > 0 = High Risk)")
    
    print("--- Model Training Complete ---")
    return model, scaler

# --- 4. MODEL PERSISTENCE ---

def save_model_and_scaler(model, scaler):
    """Saves the trained model and the scaler object."""
    try:
        # Save the trained model
        joblib.dump(model, MODEL_OUTPUT_PATH)
        # Save the scaler (CRITICAL for API prediction preprocessing)
        joblib.dump(scaler, SCALER_OUTPUT_PATH) 
        print(f"\nModel saved successfully to {MODEL_OUTPUT_PATH}")
        print(f"Scaler saved successfully to {SCALER_OUTPUT_PATH}")
    except Exception as e:
        print(f"Error saving model: {e}")

# --- 5. MAIN EXECUTION BLOCK ---

if __name__ == "__main__":
    
    print(f"Running trainer using: {DENGUE_FILE} and {CLIMATE_FILE}")
    
    # 1. Prepare Data
    df_final, FEATURES, TARGET = prepare_data()
    if df_final is None:
        exit()
    
    # 2. Train Model
    trained_model, data_scaler = train_model(df_final, FEATURES, TARGET)
    
    # 3. Save Artifacts
    save_model_and_scaler(trained_model, data_scaler)
    
    print("\nTraining workflow finished. The saved model and scaler are ready for the API server.")