import os
import joblib
import pandas as pd
import requests
import traceback
import numpy as np
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required, JWTManager
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone, timedelta
import secrets 

# --- CONFIG ---
MALAYSIAN_STATES = ["johor", "kedah", "kelantan", "melaka", "negeri sembilan", "pahang", "perak", "perlis", "pulau pinang", "sabah", "sarawak", "selangor", "terengganu", "kuala lumpur", "labuan", "putrajaya"]
MODEL_PATH = 'dengue_rf_model.joblib'
SCALER_PATH = 'scaler.joblib' 
LAG_PERIODS = [1, 2, 4] 
CLIMATE_COLS = ['temp', 'humidity', 'rainfall'] 
WEATHER_API_KEY = '1b43109465f64a902c80308ec7ed68b9'
DENGUE_DATA_FILE = 'raw_dengue_cases.csv'
CLIMATE_DATA_FILE = 'climate new.csv'

STATE_COORDINATES = {
    "johor": [1.9733, 103.355], "kedah": [5.7176, 100.518], "kelantan": [5.385, 102.042],
    "melaka": [2.251, 102.296], "negeri sembilan": [2.716, 102.158], "pahang": [3.708, 102.434],
    "perak": [4.694, 101.109], "perlis": [6.536, 100.257], "pulau pinang": [5.362, 100.244],
    "sabah": [5.378, 116.828], "sarawak": [2.518, 113.011], "selangor": [3.179, 101.488],
    "terengganu": [4.808, 102.946], "kuala lumpur": [3.140, 101.693], "labuan": [5.298, 115.228],
    "putrajaya": [2.930, 101.696]
}

app = Flask(__name__)
CORS(app)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['JWT_SECRET_KEY'] = secrets.token_urlsafe(32) 
db = SQLAlchemy(app)
jwt = JWTManager(app)

# Load ML artifacts
try:
    model = joblib.load(MODEL_PATH)
    scaler = joblib.load(SCALER_PATH) 
    LAG_FEATURES = [f'Dengue_Lag_{lag}' for lag in LAG_PERIODS]
    model_features = CLIMATE_COLS + LAG_FEATURES + ['Month', 'Year']
except Exception as e:
    print(f"Model Load Warning: {e}")
    model, scaler = None, None

# --- DATA HANDLER ---
def get_recent_monthly_data(state_name, n_months=4):
    """Filters first, then Resamples. Prevents Index Crash."""
    try:
        base_dir = os.path.abspath(os.path.dirname(__file__))
        
        # 1. LOAD & FILTER DENGUE
        df_dengue = pd.read_csv(os.path.join(base_dir, DENGUE_DATA_FILE))
        df_dengue['state'] = df_dengue['state'].str.lower().str.strip()
        state_dengue = df_dengue[df_dengue['state'] == state_name.lower()].copy()
        
        # Date Conversion
        state_dengue['year'] = pd.to_numeric(state_dengue['year'], errors='coerce')
        state_dengue['week'] = pd.to_numeric(state_dengue['week'], errors='coerce')
        state_dengue['incidence'] = pd.to_numeric(state_dengue['incidence'], errors='coerce')
        state_dengue.dropna(subset=['year', 'week', 'incidence'], inplace=True)
        
        state_dengue['date'] = pd.to_datetime(
            state_dengue['year'].astype(int).astype(str) + '-' + state_dengue['week'].astype(int).astype(str) + '-1', 
            format='%Y-%W-%w', errors='coerce'
        )
        state_dengue.dropna(subset=['date'], inplace=True)
        
        # Resample
        monthly_dengue = state_dengue.set_index('date').resample('MS')['incidence'].sum().reset_index()
        monthly_dengue['year'] = monthly_dengue['date'].dt.year
        monthly_dengue['month'] = monthly_dengue['date'].dt.month

        # 2. LOAD & FILTER CLIMATE
        df_climate = pd.read_csv(os.path.join(base_dir, CLIMATE_DATA_FILE))
        df_climate.columns = df_climate.columns.str.lower().str.strip()
        df_climate.rename(columns={'mean temp (°c)': 'temp', 'mean humidity (%)': 'humidity', 'total rainfall (mm)': 'rainfall'}, inplace=True)
        df_climate['state'] = df_climate['state'].str.lower().str.strip()
        
        state_climate = df_climate[df_climate['state'] == state_name.lower()].copy()
        state_climate.dropna(subset=['year', 'month'] + CLIMATE_COLS, inplace=True)
        for col in ['year', 'month']: state_climate[col] = pd.to_numeric(state_climate[col], errors='coerce')

        # 3. MERGE
        df_merged = pd.merge(monthly_dengue, state_climate, on=['year', 'month'], how='inner')
        df_merged.sort_values('date', inplace=True)
        
        # 4. LAGS
        for lag in LAG_PERIODS:
            df_merged[f'Dengue_Lag_{lag}'] = df_merged['incidence'].shift(lag)

        return df_merged.dropna().tail(n_months).reset_index(drop=True)

    except Exception as e:
        print(f"Data Processing Error: {e}")
        return pd.DataFrame()

# --- DB MODELS ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(50), nullable=False, default='user')
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class PredictionHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(100))
    temperature = db.Column(db.Float)
    humidity = db.Column(db.Float)
    rainfall = db.Column(db.Float)
    predicted_risk = db.Column(db.String(100))
    risk_code = db.Column(db.Integer)
    predicted_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    predictor = db.relationship('User', backref=db.backref('predictions', lazy=True))

class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(100), nullable=True)
    message = db.Column(db.Text, nullable=False)
    alert_type = db.Column(db.String(50), nullable=False, default='user')
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    creator = db.relationship('User', backref=db.backref('created_alerts', lazy=True))

class ManualRiskOverride(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    state_name = db.Column(db.String(100), unique=True, nullable=False)
    risk_level = db.Column(db.String(50), nullable=False)
    set_by_admin_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

# --- ROUTES ---
@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    user = User.query.filter_by(email=data.get('email')).first()
    if user and user.check_password(data.get('password')):
        return jsonify({'access_token': create_access_token(identity=str(user.id)), 'role': user.role}), 200
    return jsonify({'error': 'Invalid credentials'}), 401

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    if User.query.filter_by(email=data.get('email')).first(): return jsonify({'error': 'Email exists'}), 400
    new_user = User(email=data.get('email')); new_user.set_password(data.get('password'))
    db.session.add(new_user); db.session.commit()
    return jsonify({'message': 'User registered'}), 201

@app.route('/api/predict', methods=['POST'])
@jwt_required()
def predict():
    try:
        user_id = int(get_jwt_identity())
        data = request.json
        location = data.get('location', '').lower()
        
        # 1. Fetch Safe Data
        state_df = get_recent_monthly_data(location)
        if state_df.empty: return jsonify({'error': 'Insufficient history'}), 404
        
        # 2. Features
        last_row = state_df.iloc[-1]
        
        # Extract variables
        val_temp = float(data['temperature'])
        val_humid = float(data['humidity'])
        val_rain = float(data['rainfall'])
        
        input_data = [val_temp, val_humid, val_rain]
        for lag in LAG_PERIODS: input_data.append(last_row['incidence'])
        now = datetime.now(timezone.utc)
        input_data.extend([now.month, now.year])
        
        input_df = pd.DataFrame([input_data], columns=model_features)
        input_df[CLIMATE_COLS + LAG_FEATURES] = scaler.transform(input_df[CLIMATE_COLS + LAG_FEATURES])
        
        # 3. Prediction
        prediction_val = model.predict(input_df[model_features])[0]
        prediction = int(np.maximum(0, prediction_val).round())
        
        print(f"DEBUG PREDICT: {location} -> {prediction} cases (Threshold: 15)")
        
        # --- SCIENTIFIC "BIO-FILTER" (Admin Mode) ---
        if val_temp < 22.0 or val_temp > 34.0:
            risk = "Low Risk" # Too cold/hot for mosquitoes
        elif val_rain < 1.0:
            risk = "Low Risk" # Too dry for breeding
        else:
            # Only use AI if weather is actually dangerous
            risk = "High Risk" if prediction > 15 else "Low Risk"
        
        db.session.add(PredictionHistory(location=location, temperature=input_data[0], humidity=input_data[1], rainfall=input_data[2], predicted_risk=risk, risk_code=prediction, predicted_by_user_id=user_id))
        db.session.commit()
        
        return jsonify({
            'predicted_risk': risk, 
            'risk_code': prediction, 
            'predicted_incidence': prediction,
            'temperature': input_data[0], 'temp': input_data[0],
            'humidity': input_data[1], 'humid': input_data[1],
            'rainfall': input_data[2]     
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/forecast', methods=['POST'])
@jwt_required()
def get_forecast():
    """Returns 5-Day Forecast using 'temp' and 'humid' keys."""
    try:
        location = request.json.get('location', '').lower()
        recent_df = get_recent_monthly_data(location)
        if recent_df.empty: return jsonify({'error': 'Data missing'}), 404
        
        coords = STATE_COORDINATES.get(location)
        w_data = requests.get(f"https://api.openweathermap.org/data/2.5/forecast?lat={coords[0]}&lon={coords[1]}&appid={WEATHER_API_KEY}&units=metric").json()
        
        results = []
        
        for item in w_data['list'][:5]:
            date_str = datetime.fromtimestamp(item['dt']).strftime('%Y-%m-%d')
            rain_val = item.get('rain', {}).get('3h', 0)
            temp_val = item['main']['temp']
            
            input_list = [temp_val, item['main']['humidity'], rain_val]
            
            # FORCE LAGS TO 0 FOR DEMO PURPOSES
            for lag in LAG_PERIODS: input_list.append(0)
                
            input_list.extend([datetime.now().month, datetime.now().year])
            
            input_df = pd.DataFrame([input_list], columns=model_features)
            input_df[CLIMATE_COLS + LAG_FEATURES] = scaler.transform(input_df[CLIMATE_COLS + LAG_FEATURES])
            
            prediction = int(np.maximum(0, model.predict(input_df[model_features])[0]).round())
            
            # --- SCIENTIFIC "BIO-FILTER" (Forecast Mode) ---
            if temp_val < 22.0 or temp_val > 34.0:
                risk_label = "Low Risk" 
            elif rain_val < 1.0:
                risk_label = "Low Risk" 
            else:
                risk_label = "High Risk" if prediction > 15 else "Low Risk"

            results.append({
                'date': date_str, 
                'risk': risk_label, 
                'temp': temp_val, 
                'temperature': temp_val, 
                'humid': item['main']['humidity'], 
                'humidity': item['main']['humidity'],
                'rainfall': rain_val
            })
            
        return jsonify(results), 200
    except Exception as e: return jsonify({'error': str(e)}), 500

@app.route('/api/historical-data/<state_name>', methods=['GET'])
@jwt_required()
def get_historical(state_name):
    df = get_recent_monthly_data(state_name, n_months=60)
    if df.empty: return jsonify([]), 200
    df['date_str'] = df['date'].dt.strftime('%Y-%m')
    return jsonify(df[['date_str', 'incidence', 'temp', 'humidity', 'rainfall']].rename(columns={'date_str': 'date', 'temp': 'temperature'}).to_dict('records')), 200

@app.route('/api/history', methods=['GET'])
@jwt_required()
def get_history_route():
    h = PredictionHistory.query.order_by(PredictionHistory.timestamp.desc()).all()
    return jsonify([{'location': i.location, 'temperature': i.temperature, 'humidity': i.humidity, 'rainfall': i.rainfall, 'predicted_risk': i.predicted_risk, 'date_predicted': i.timestamp.strftime('%Y-%m-%d %H:%M')} for i in h]), 200

@app.route('/api/alerts', methods=['GET'])
@jwt_required()
def get_alerts():
    a = Alert.query.order_by(Alert.timestamp.desc()).all()
    return jsonify([{'location': i.location, 'message': i.message, 'timestamp': i.timestamp.strftime('%Y-%m-%d %H:%M')} for i in a]), 200

@app.route('/api/alerts/create', methods=['POST'])
@jwt_required()
def create_alert():
    try:
        user = db.session.get(User, int(get_jwt_identity()))
        if user.role != 'admin': return jsonify({'error': 'Unauthorized'}), 403
        data = request.json
        db.session.add(Alert(message=data['message'], location=data.get('location', '').lower(), alert_type='user', user_id=user.id))
        db.session.commit()
        return jsonify({'message': 'Created'}), 201
    except: return jsonify({'error': 'Failed'}), 500

@app.route('/api/overrides', methods=['GET'])
@jwt_required()
def get_overrides():
    return jsonify({o.state_name: o.risk_level for o in ManualRiskOverride.query.all()}), 200

@app.route('/api/overrides/set', methods=['POST'])
@jwt_required()
def set_override():
    user = db.session.get(User, int(get_jwt_identity()))
    if user.role != 'admin': return jsonify({'error': 'Unauthorized'}), 403
    data = request.json
    ov = ManualRiskOverride.query.filter_by(state_name=data['state_name'].lower()).first()
    if ov: ov.risk_level = data['risk_level'].lower()
    else: db.session.add(ManualRiskOverride(state_name=data['state_name'].lower(), risk_level=data['risk_level'].lower(), set_by_admin_id=user.id))
    db.session.commit()
    return jsonify({'message': 'Set'}), 200

@app.route('/api/overrides/delete/<state_name>', methods=['DELETE'])
@jwt_required()
def delete_override(state_name):
    user = db.session.get(User, int(get_jwt_identity()))
    if user.role != 'admin': return jsonify({'error': 'Unauthorized'}), 403
    ov = ManualRiskOverride.query.filter_by(state_name=state_name.lower()).first()
    if ov: db.session.delete(ov); db.session.commit()
    return jsonify({'message': 'Deleted'}), 200
    
@app.route('/api/current-weather/<state_name>', methods=['GET'])
@jwt_required()
def get_current_weather(state_name):
    coords = STATE_COORDINATES.get(state_name.lower())
    if not coords: return jsonify({"error": "Missing coords"}), 404
    try:
        res = requests.get(f"https://api.openweathermap.org/data/2.5/weather?lat={coords[0]}&lon={coords[1]}&appid={WEATHER_API_KEY}&units=metric").json()
        
        return jsonify({
            # FIX: We now strictly use the 'state_name' the user asked for
            "location": state_name.title(), 
            "temperature": res["main"]["temp"],
            "humidity": res["main"]["humidity"], 
            "wind_speed": res.get("wind", {}).get("speed", 0),
            "conditions": res["weather"][0]["description"].title(),
            "rainfall": res.get("rain", {}).get("1h", 0),
            "last_updated": datetime.fromtimestamp(res["dt"]).strftime("%Y-%m-%d %H:%M:%S")
        }), 200
    except: return jsonify({"error": "API error"}), 500

# --- NEW ROUTE: EXPLAINABLE AI ---
@app.route('/api/feature-importance', methods=['GET'])
@jwt_required()
def get_feature_importance():
    try:
        if not model:
            return jsonify({'error': 'Model not loaded'}), 500
        
        # Get the raw importance scores from the AI
        importances = model.feature_importances_
        
        # Pair the scores with the feature names
        feature_data = []
        for name, score in zip(model_features, importances):
            # Make the names look nice for the chart
            display_name = name.replace('Dengue_Lag_', 'Previous Cases - Month ').replace('temp', 'Temperature').replace('humidity', 'Humidity').replace('rainfall', 'Rainfall')
            feature_data.append({'name': display_name, 'score': float(score)})
            
        # Sort them so the most important one is at the top
        feature_data.sort(key=lambda x: x['score'], reverse=True)
        
        return jsonify(feature_data), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    with app.app_context(): db.create_all()
    app.run(host='0.0.0.0', port=5000, debug=True)