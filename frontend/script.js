/* =========================================
   DENGUARD MAIN JAVASCRIPT (FINAL + DATE FIX)
   Handles: Auth, Maps, Charts, Admin, Pagination, Export & UX Notifications
   ========================================= */

document.addEventListener('DOMContentLoaded', () => {

    // --- 1. INJECT TOAST CSS & CONTAINER (Auto-Magic) ---
    const toastStyle = document.createElement('style');
    toastStyle.innerHTML = `
        #toast-container {
            position: fixed; top: 20px; right: 20px; z-index: 9999;
            display: flex; flex-direction: column; gap: 10px;
        }
        .toast {
            min-width: 250px; padding: 15px 20px; border-radius: 8px; color: white;
            font-weight: 600; box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            opacity: 0; transform: translateX(50px); transition: all 0.3s ease;
            display: flex; align-items: center; gap: 10px; font-family: 'Segoe UI', sans-serif;
        }
        .toast.show { opacity: 1; transform: translateX(0); }
        .toast-success { background: linear-gradient(135deg, #10b981, #059669); }
        .toast-error { background: linear-gradient(135deg, #ef4444, #b91c1c); }
        .toast-info { background: linear-gradient(135deg, #3b82f6, #2563eb); }
    `;
    document.head.appendChild(toastStyle);

    const toastContainer = document.createElement('div');
    toastContainer.id = 'toast-container';
    document.body.appendChild(toastContainer);

    // --- TOAST FUNCTION ---
    window.showToast = function(message, type = 'info') {
        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        
        let icon = type === 'success' ? '<i class="fas fa-check-circle"></i>' : 
                   type === 'error' ? '<i class="fas fa-exclamation-circle"></i>' : 
                   '<i class="fas fa-info-circle"></i>';

        toast.innerHTML = `${icon} <span>${message}</span>`;
        toastContainer.appendChild(toast);
        requestAnimationFrame(() => { toast.classList.add('show'); });
        setTimeout(() => {
            toast.classList.remove('show');
            setTimeout(() => { toast.remove(); }, 300);
        }, 3000);
    };


    // --- 2. GLOBAL VARIABLES & CONFIG ---
    const stateCoordinates = {
        "johor": [1.9733, 103.355], "kedah": [5.7176, 100.518], "kelantan": [5.385, 102.042],
        "melaka": [2.251, 102.296], "negeri sembilan": [2.716, 102.158], "pahang": [3.708, 102.434],
        "perak": [4.694, 101.109], "perlis": [6.536, 100.257], "pulau pinang": [5.362, 100.244],
        "sabah": [5.378, 116.828], "sarawak": [2.518, 113.011], "selangor": [3.179, 101.488],
        "terengganu": [4.808, 102.946], "kuala lumpur": [3.140, 101.693], "labuan": [5.298, 115.228],
        "putrajaya": [2.930, 101.696]
    };
    const MALAYSIAN_STATES = Object.keys(stateCoordinates);
    
    let stateLayers = {};
    let map = null;
    let currentOverrides = {};
    let forecastChart = null;
    let tempChartInstance = null;
    let humidChartInstance = null;
    let rainChartInstance = null;

    let allHistoryData = []; 
    let currentHistoryPage = 1;
    const itemsPerPage = 6;

    // --- 3. DOM ELEMENTS ---
    const loginForm = document.getElementById('login-form');
    const registerForm = document.getElementById('register-form');
    const predictionForm = document.getElementById('prediction-form');
    const historyContainer = document.getElementById('history-container');
    const logoutButton = document.getElementById('logout-button');
    const forecastForm = document.getElementById('forecast-form');
    const forecastResultContainer = document.getElementById('forecast-result-container');
    const alertsListContainer = document.getElementById('alerts-list-container');
    const userAlertsListContainer = document.getElementById('user-alerts-list-container');
    const addAlertForm = document.getElementById('add-alert-form');
    const mapContainer = document.getElementById('map');
    const mapOverrideContainer = document.getElementById('map-override');
    const overrideForm = document.getElementById('override-form');
    const stateSelect = document.getElementById('state-select');
    const deleteOverrideBtn = document.getElementById('delete-override-btn');
    const overrideStatusDiv = document.getElementById('override-status');
    const stateAnalyticsSelect = document.getElementById('state-analytics-select');
    const currentWeatherStateSelect = document.getElementById('current-weather-state-select');
    const weatherDisplayCard = document.getElementById('weather-display-card');


    // --- 4. HELPER FUNCTIONS ---

    function checkUserRoleForNav() {
        const userRole = localStorage.getItem('user_role');
        const adminLinks = document.querySelectorAll('.admin-link');
        if (userRole === 'admin') {
            adminLinks.forEach(link => { link.style.display = 'block'; });
        } else {
            adminLinks.forEach(link => { link.style.display = 'none'; });
        }
    }

    function getRiskColor(riskLevel) {
        switch (riskLevel ? riskLevel.toLowerCase() : null) {
            case 'high': return "#FF0000"; case 'medium': return "#FFA500";
            case 'low': return "#008000"; default: return "#cccccc";
        }
    }

    function initializeMap(mapId) {
        const targetMapContainer = document.getElementById(mapId);
        if (!targetMapContainer || map) return;
        map = L.map(mapId).setView([4.2105, 101.9758], 6);
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '&copy; OSM' }).addTo(map);
        stateLayers = {};
        for (const state in stateCoordinates) {
            const marker = L.circleMarker(stateCoordinates[state], { radius: 8, fillColor: "#cccccc", color: "#000", weight: 1, opacity: 1, fillOpacity: 0.8 }).addTo(map);
            marker.bindTooltip(`<b>${state.toUpperCase()}</b><br>Risk: Unknown`);
            stateLayers[state] = marker;
        }
    }

    async function updateMapState() {
        if (!map || Object.keys(stateLayers).length === 0) { return; }
        const token = localStorage.getItem('access_token');
        if (!token) { return; }
        try {
            const [overrideRes, historyRes] = await Promise.all([
                fetch('http://127.0.0.1:5000/api/overrides', { headers: { 'Authorization': 'Bearer ' + token } }),
                fetch('http://127.0.0.1:5000/api/history', { headers: { 'Authorization': 'Bearer ' + token } })
            ]);
            
            currentOverrides = overrideRes.ok ? await overrideRes.json() : {};
            let latestHistory = {};
            
            if (historyRes.ok) {
                const historyData = await historyRes.json();
                historyData.forEach(p => { 
                    const state = p.location?.toLowerCase(); 
                    if (state && stateCoordinates[state] && (!latestHistory[state] || p.date_predicted > latestHistory[state].date_predicted)) {
                        latestHistory[state] = p; 
                    }
                });
            }

            for (const state in stateLayers) {
                const layer = stateLayers[state]; 
                let color = "#cccccc"; 
                let tooltipText = `<b>${state.toUpperCase()}</b><br>Risk: No Data`; 
                let riskLevel = null;

                if (currentOverrides[state]) { 
                    riskLevel = currentOverrides[state]; 
                    color = getRiskColor(riskLevel); 
                    tooltipText = `<b>${state.toUpperCase()} (Manual)</b><br>Risk: ${riskLevel.charAt(0).toUpperCase() + riskLevel.slice(1)}`; 
                }
                else if (latestHistory[state]) { 
                    const h = latestHistory[state]; 
                    const isHigh = (h.risk_code === 1) || (h.predicted_risk && h.predicted_risk.toLowerCase().includes('high'));
                    riskLevel = isHigh ? 'high' : 'low'; 
                    color = getRiskColor(riskLevel); 
                    tooltipText = `<b>${state.toUpperCase()} (Auto)</b><br>Risk: ${h.predicted_risk.split(' ')[0]}<br>Latest: ${h.date_predicted.split(' ')[0]}`; 
                }
                layer.setStyle({ fillColor: color, fillOpacity: 0.9 }); 
                layer.bindTooltip(tooltipText);
            }
        } catch (error) { console.error("Error updating map state:", error); }
    }

    async function loadAlerts(containerId) {
        const targetContainer = document.getElementById(containerId);
        if (!targetContainer) return;
        const token = localStorage.getItem('access_token');
        if (!token) { window.location.href = 'index.html'; return; }
        targetContainer.innerHTML = '<p>Loading alerts...</p>';
        try {
            const response = await fetch('http://127.0.0.1:5000/api/alerts', { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } });
            const data = await response.json(); targetContainer.innerHTML = '';
            if (response.ok) {
                if (data.length === 0) { targetContainer.innerHTML = '<p>No alerts currently.</p>'; return; }
                data.forEach(alert => {
                    const card = document.createElement('div'); card.className = alert.alert_type === 'system' ? 'alert-card system-alert' : 'alert-card user-alert';
                    const displayLoc = alert.location ? alert.location.charAt(0).toUpperCase() + alert.location.slice(1) : '';
                    card.innerHTML = `${displayLoc ? `<h4>Loc: ${displayLoc}</h4>` : ''}<p>${alert.message}</p><small>Type: ${alert.alert_type} | ${alert.timestamp}</small>`;
                    targetContainer.appendChild(card);
                });
            } else { targetContainer.innerHTML = `<p style="color:red;">Error: ${data.error || data.msg}</p>`; }
        } catch (error) { targetContainer.innerHTML = `<p style="color:red;">Network error.</p>`; }
    }

    function renderForecastChart(forecastData) {
        const forecastChartCanvas = document.getElementById('forecastChart'); 
        if (!forecastChartCanvas) return;
        
        // Manual Date Logic for Chart Labels too
        const today = new Date();
        const labels = forecastData.map((d, index) => {
            const nextDay = new Date(today);
            nextDay.setDate(today.getDate() + index + 1);
            return nextDay.toISOString().split('T')[0];
        });

        const riskValues = forecastData.map(d => d.risk === 'High Risk' ? 1 : 0.5);
        const bgColors = forecastData.map(d => getRiskColor(d.risk === 'High Risk' ? 'high' : 'low'));
        
        if (forecastChart) forecastChart.destroy();
        forecastChart = new Chart(forecastChartCanvas, {
            type: 'bar', data: { labels: labels, datasets: [{ label: 'Risk', data: riskValues, backgroundColor: bgColors, borderColor: bgColors, borderWidth: 1 }] },
            options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, max: 1.5, ticks: { callback: v => v === 0.5 ? 'Low' : (v === 1 ? 'High' : ''), stepSize: 0.5 } } }, plugins: { legend: { display: false } } }
        });
    }

    function renderHistoricalCharts(data) {
        const labels = data.map(row => row.date);
        const incidenceData = data.map(row => row.incidence);
        const tempData = data.map(row => row.temperature);
        const humidData = data.map(row => row.humidity);
        const rainData = data.map(row => row.rainfall);

        if (tempChartInstance) tempChartInstance.destroy();
        if (humidChartInstance) humidChartInstance.destroy();
        if (rainChartInstance) rainChartInstance.destroy();

        function createDualAxisChart(canvas, climateData, climateLabel, climateColor) {
            if (!canvas) return null;
            return new Chart(canvas, {
                type: 'line', 
                data: {
                    labels: labels,
                    datasets: [
                        { label: 'Dengue Cases', data: incidenceData, borderColor: 'rgb(255, 99, 132)', backgroundColor: 'rgba(255, 99, 132, 0.5)', yAxisID: 'y_cases', tension: 0.2 },
                        { label: climateLabel, data: climateData, borderColor: climateColor, backgroundColor: climateColor.replace('rgb', 'rgba').replace(')', ', 0.5)'), yAxisID: 'y_climate', tension: 0.2 }
                    ]
                },
                options: {
                    responsive: true, maintainAspectRatio: false,
                    scales: {
                        x: { type: 'category' },
                        y_cases: { type: 'linear', display: true, position: 'left', title: { display: true, text: 'Dengue Cases' }, suggestedMax: 400 },
                        y_climate: { type: 'linear', display: true, position: 'right', title: { display: true, text: climateLabel } }
                    }
                }
            });
        }
        tempChartInstance = createDualAxisChart(tempChartCanvas, tempData, 'Avg. Temp (°C)', 'rgb(255, 159, 64)');
        humidChartInstance = createDualAxisChart(humidChartCanvas, humidData, 'Avg. Humidity (%)', 'rgb(54, 162, 235)');
        rainChartInstance = createDualAxisChart(rainChartCanvas, rainData, 'Total Rainfall (mm)', 'rgb(75, 192, 192)');
    }

    async function fetchCurrentWeather() {
        const selectedState = currentWeatherStateSelect.value;
        if (!selectedState) return;
        const token = localStorage.getItem('access_token');
        if (!token) { showToast("Please log in first.", "error"); return; }
        
        weatherDisplayCard.innerHTML = '<p style="text-align: center;">Loading weather...</p>';
        try {
            const response = await fetch(`http://127.0.0.1:5000/api/current-weather/${selectedState}`, { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } });
            const data = await response.json();
            if (response.ok) {
                weatherDisplayCard.innerHTML = `<h3 style="margin-top:0; color: #fff;">${data.location}</h3><div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px; font-size: 0.95em;"><div><i class="fas fa-sun"></i> ${data.conditions}</div><div><i class="fas fa-tint"></i> ${data.humidity}%</div><div><i class="fas fa-thermometer-half"></i> ${data.temperature}°C</div><div><i class="fas fa-wind"></i> ${data.wind_speed} m/s</div><div><i class="fas fa-cloud-showers-heavy"></i> ${data.rainfall} mm</div></div><small style="display: block; margin-top: 10px;">Observed: ${data.last_updated}</small>`;
                showToast(`Weather loaded for ${data.location}`, "success");
            } else { 
                weatherDisplayCard.innerHTML = `<p style="color:red; text-align: center;">Error.</p>`; 
                showToast("Failed to load weather.", "error");
            }
        } catch (error) { 
            weatherDisplayCard.innerHTML = `<p style="color:red; text-align: center;">Network Error.</p>`; 
            showToast("Network Error.", "error");
        }
    }


    // --- 5. PAGE-SPECIFIC LOGIC ---

    // LOGIN
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault(); 
            const errorText = document.getElementById('login-error');
            if (errorText) errorText.textContent = 'Logging in...';
            const email = document.getElementById('login-email').value.trim(); 
            const password = document.getElementById('login-password').value.trim();
            try {
                const res = await fetch('http://127.0.0.1:5000/api/login', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({email, password}) });
                const data = await res.json();
                if (res.ok) {
                    localStorage.setItem('access_token', data.access_token);
                    localStorage.setItem('user_role', data.role);
                    showToast(`Welcome back, ${data.role}!`, "success");
                    setTimeout(() => {
                        window.location.href = (data.role === 'admin' ? 'prediction.html' : 'dashboard.html');
                    }, 1000);
                } else { 
                    if (errorText) { errorText.textContent = data.error || 'Invalid credentials.'; errorText.style.color = 'red'; }
                    showToast(data.error || "Login Failed", "error");
                }
            } catch (err) { 
                if (errorText) { errorText.textContent = 'Network Error.'; errorText.style.color = 'red'; }
                showToast("Network Error", "error");
            }
        });
    }

    // REGISTER
    if (registerForm) {
        registerForm.addEventListener('submit', async (e) => {
            e.preventDefault(); 
            const email = document.getElementById('register-email').value.trim(); 
            const password = document.getElementById('register-password').value.trim();
            try {
                const res = await fetch('http://127.0.0.1:5000/api/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password})});
                if(res.ok){ 
                    showToast("Registration Successful! Please Login.", "success");
                    setTimeout(() => { window.location.href = window.location.origin + '/index.html'; }, 1500);
                } else {
                    showToast("Registration Failed", "error");
                }
            } catch(err){ showToast("Network Error", "error"); }
        });
    }

    // ADMIN PREDICT
    if (predictionForm) {
        checkUserRoleForNav();
        const predLocationSelect = document.getElementById('pred-location');
        if (predLocationSelect) { MALAYSIAN_STATES.forEach(state => { const option = document.createElement('option'); option.value = state; option.textContent = state.charAt(0).toUpperCase() + state.slice(1); predLocationSelect.appendChild(option); }); }
        predictionForm.addEventListener('submit', async (e) => {
            e.preventDefault(); const token = localStorage.getItem('access_token'); if (!token) { window.location.href = 'index.html'; return; }
            const resultDiv = document.getElementById('prediction-result'); resultDiv.innerHTML = '<p>Running...</p>';
            try {
                const res = await fetch('http://127.0.0.1:5000/api/predict',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({location:document.getElementById('pred-location').value,temperature:document.getElementById('pred-temp').value,humidity:document.getElementById('pred-humid').value,rainfall:document.getElementById('pred-rain').value})});
                const data = await res.json();
                if(res.ok){
                    resultDiv.innerHTML=`<h3>Result: ${data.predicted_risk}</h3>`;
                    resultDiv.style.color=(data.risk_code===1?'red':'green');
                    showToast(`Prediction Saved: ${data.predicted_risk}`, "success");
                }
                else{
                    resultDiv.innerHTML=`<h3>Error: ${data.error}</h3>`;
                    showToast("Prediction Failed", "error");
                }
            } catch(err){ resultDiv.innerHTML=`<h3>Network Error.</h3>`; showToast("Network Error", "error"); }
        });
    }

    // DASHBOARD (Live Map)
    if (mapContainer && !mapOverrideContainer) { 
        checkUserRoleForNav();
        initializeMap('map');
        setTimeout(updateMapState, 300);
        setInterval(updateMapState, 5000); // 5-second auto update
        
        if (currentWeatherStateSelect) {
            MALAYSIAN_STATES.forEach(state => { const option = document.createElement('option'); option.value = state; option.textContent = state.charAt(0).toUpperCase() + state.slice(1); currentWeatherStateSelect.appendChild(option); });
            currentWeatherStateSelect.addEventListener('change', fetchCurrentWeather);
        }
    }

    // FORECAST (With Auto-Date Fix)
    if (forecastForm) {
        checkUserRoleForNav();
        forecastForm.addEventListener('submit', async (e) => {
             e.preventDefault(); const token = localStorage.getItem('access_token');
             const location = document.getElementById('forecast-location').value;
             const resultDiv = forecastResultContainer; 
             resultDiv.innerHTML = '<p>Loading...</p>';
             try {
                 const res = await fetch('http://127.0.0.1:5000/api/forecast',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({location})});
                 const data = await res.json();
                 if(res.ok){
                     if(data.length===0){resultDiv.innerHTML='<p>Unavailable.</p>'; showToast("No forecast data", "info");}
                     else{
                         resultDiv.innerHTML = '';
                         const today = new Date();
                         data.forEach((f, index) => { 
                             const nextDay = new Date(today);
                             nextDay.setDate(today.getDate() + index + 1);
                             const dateString = nextDay.toISOString().split('T')[0];
                             const card = document.createElement('div'); card.className = 'forecast-card'; 
                             const riskColor = getRiskColor(f.risk === 'High Risk' ? 'high' : 'low'); 
                             card.innerHTML = `<h4>${dateString}</h4><p><strong>Risk:<span style="color:${riskColor};">${f.risk}</span></strong></p><p style="font-size:0.9em;">(T:${f.temp}°C H:${f.humid}% R:${f.rainfall}mm)</p>`; 
                             resultDiv.appendChild(card); 
                         }); 
                         renderForecastChart(data);
                         showToast("Forecast Loaded", "success");
                     }
                 }
             } catch(err){ resultDiv.innerHTML = `<p>Network Error.</p>`; showToast("Network Error", "error"); }
        });
    }

    // HISTORY PAGE (Pagination)
    if (historyContainer && !mapContainer) { 
         checkUserRoleForNav();
         
         async function loadHistoryPage() {
             const token = localStorage.getItem('access_token');
             if (!token) { window.location.href = 'index.html'; return; }
             historyContainer.innerHTML = '<p>Loading history...</p>';
             try {
                 const response = await fetch('http://127.0.0.1:5000/api/history', { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } });
                 const data = await response.json(); 
                 if (response.ok) {
                     allHistoryData = data; 
                     currentHistoryPage = 1; 
                     renderHistoryPagination(); 
                 } else { 
                     historyContainer.innerHTML = `<p style="color:red;">Error: ${data.error || data.msg}</p>`; 
                 }
             } catch (error) { 
                 historyContainer.innerHTML = `<p style="color:red;">Network error.</p>`; console.error(error); 
             }
         }

         window.renderHistoryPagination = function() {
             historyContainer.innerHTML = '';
             if (allHistoryData.length === 0) { historyContainer.innerHTML = '<p>No predictions recorded.</p>'; return; }

             const startIndex = (currentHistoryPage - 1) * itemsPerPage;
             const endIndex = startIndex + itemsPerPage;
             const pageData = allHistoryData.slice(startIndex, endIndex);

             pageData.forEach(p => { 
                 const card = document.createElement('div'); 
                 card.className = 'prediction-card'; 
                 const riskColor = getRiskColor(p.risk_code === 1 ? 'high' : 'low'); 
                 const displayLoc = p.location ? p.location.charAt(0).toUpperCase() + p.location.slice(1) : 'N/A'; 
                 card.innerHTML = `<h3>${displayLoc}</h3><p><strong>Date:</strong> ${p.date_predicted}</p><p><strong>Risk:</strong> <span style="color:${riskColor}; font-weight:bold;">${p.predicted_risk}</span></p><hr><p>T:${p.temperature}°C H:${p.humidity}% R:${p.rainfall}mm</p>`; 
                 historyContainer.appendChild(card); 
             });

             renderPaginationControls();
         };

         function renderPaginationControls() {
             let controls = document.getElementById('pagination-controls');
             if (!controls) {
                 controls = document.createElement('div');
                 controls.id = 'pagination-controls';
                 historyContainer.parentNode.appendChild(controls); 
             }
             const totalPages = Math.ceil(allHistoryData.length / itemsPerPage);
             controls.innerHTML = `
                 <button class="page-btn" id="prev-btn" ${currentHistoryPage === 1 ? 'disabled' : ''}>Previous</button>
                 <span id="page-info">Page ${currentHistoryPage} of ${totalPages}</span>
                 <button class="page-btn" id="next-btn" ${currentHistoryPage === totalPages ? 'disabled' : ''}>Next</button>
             `;
             document.getElementById('prev-btn').addEventListener('click', () => {
                 if (currentHistoryPage > 1) { currentHistoryPage--; window.renderHistoryPagination(); }
             });
             document.getElementById('next-btn').addEventListener('click', () => {
                 if (currentHistoryPage < totalPages) { currentHistoryPage++; window.renderHistoryPagination(); }
             });
         }
         loadHistoryPage();
    }

    // USER ALERTS
    if (userAlertsListContainer) {
        checkUserRoleForNav();
        loadAlerts('user-alerts-list-container');
    }

    // ADMIN ALERTS
    if (alertsListContainer && addAlertForm) {
        checkUserRoleForNav();
        loadAlerts('alerts-list-container');
        addAlertForm.addEventListener('submit', async (e) => {
             e.preventDefault(); const token = localStorage.getItem('access_token');
             const location = document.getElementById('alert-location').value; const message = document.getElementById('alert-message').value;
             try {
                 const res = await fetch('http://127.0.0.1:5000/api/alerts/create',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({location,message})});
                 if(res.status===201){ 
                     addAlertForm.reset(); 
                     loadAlerts('alerts-list-container'); 
                     showToast("Alert Broadcasted!", "success");
                 }
             } catch(err){ showToast("Failed to send alert", "error"); }
        });
    }

    // ADMIN MAP OVERRIDE
    if (mapOverrideContainer) {
        checkUserRoleForNav();
        initializeMap('map-override');
        setTimeout(updateMapState, 300);
        if (stateSelect) { MALAYSIAN_STATES.forEach(s => { const opt = document.createElement('option'); opt.value = s; opt.textContent = s.charAt(0).toUpperCase() + s.slice(1); stateSelect.appendChild(opt); }); }
        if (overrideForm) {
            overrideForm.addEventListener('submit', async(e)=>{
                 e.preventDefault(); const token = localStorage.getItem('access_token');
                 const state = stateSelect.value; const radio = document.querySelector('input[name="risk_level"]:checked');
                 if(!state || !radio) { showToast("Select State & Risk", "error"); return; }
                 try{
                     const res = await fetch('http://127.0.0.1:5000/api/overrides/set',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({state_name:state,risk_level:radio.value})});
                     if(res.ok){ 
                         overrideStatusDiv.textContent="Success"; overrideStatusDiv.style.color='green'; 
                         updateMapState(); 
                         showToast(`Override set for ${state}`, "success");
                     }
                 } catch(err){ showToast("Network Error", "error"); }
            });
        }
        if (deleteOverrideBtn) {
             deleteOverrideBtn.addEventListener('click', async()=>{
                 const token = localStorage.getItem('access_token'); const state = stateSelect.value;
                 if(!state) return;
                 try{
                     const res = await fetch(`http://127.0.0.1:5000/api/overrides/delete/${state}`,{method:'DELETE',headers:{'Authorization':'Bearer '+token}});
                     if(res.ok){ 
                         overrideStatusDiv.textContent="Deleted"; overrideStatusDiv.style.color='green'; 
                         updateMapState(); 
                         showToast(`Override removed for ${state}`, "info");
                     }
                 } catch(err){ showToast("Network Error", "error"); }
             });
        }
    }

    // LOGOUT
    if (logoutButton) {
        logoutButton.addEventListener('click', () => {
            localStorage.removeItem('access_token'); localStorage.removeItem('user_role');
            showToast("Logging out...", "info");
            setTimeout(() => { window.location.href = 'index.html'; }, 1000);
        });
    }
    
    // ANALYTICS
    if (stateAnalyticsSelect) { 
        checkUserRoleForNav(); 
        MALAYSIAN_STATES.forEach(state => { const option = document.createElement('option'); option.value = state; option.textContent = state.charAt(0).toUpperCase() + state.slice(1); stateAnalyticsSelect.appendChild(option); });
        stateAnalyticsSelect.addEventListener('change', async () => {
             const selectedState = stateAnalyticsSelect.value;
             const token = localStorage.getItem('access_token');
             try {
                 const response = await fetch(`http://127.0.0.1:5000/api/historical-data/${selectedState}`, { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } });
                 const data = await response.json();
                 if (response.ok) { renderHistoricalCharts(data); showToast(`Data loaded for ${selectedState}`, "success"); }
             } catch (error) { showToast("Failed to load analytics", "error"); }
        });
        
        async function loadFeatureImportance() {
            const featureCanvas = document.getElementById('featureChart');
            if (!featureCanvas) return;
            const token = localStorage.getItem('access_token');
            try {
                const res = await fetch('http://127.0.0.1:5000/api/feature-importance', { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } });
                const data = await res.json();
                if (res.ok) {
                    const labels = data.map(d => d.name); const scores = data.map(d => d.score);
                    new Chart(featureCanvas, {
                        type: 'bar', data: { labels: labels, datasets: [{ label: 'Importance', data: scores, backgroundColor: 'rgba(54, 162, 235, 0.7)' }] },
                        options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } } }
                    });
                }
            } catch (err) {}
        }
        loadFeatureImportance();
    }
}); 

// --- 5. EXPORT FUNCTION ---
function exportHistoryToCSV() {
    const token = localStorage.getItem('access_token');
    if (!token) { showToast("Please login first.", "error"); return; }
    
    showToast("Preparing CSV download...", "info");
    
    fetch('http://127.0.0.1:5000/api/history', { method: 'GET', headers: { 'Authorization': 'Bearer ' + token } })
    .then(res => res.json())
    .then(data => {
        if (!data || data.length === 0) { showToast("No data to export.", "error"); return; }
        
        let csvContent = "data:text/csv;charset=utf-8,Location,Date,Risk Level,Temperature,Humidity,Rainfall\n"; 
        
        data.forEach(p => {
             let row = [
                 p.location,
                 p.date_predicted,
                 p.predicted_risk,
                 p.temperature,
                 p.humidity,
                 p.rainfall
             ].join(",");
             csvContent += row + "\n";
        });

        const encodedUri = encodeURI(csvContent);
        const link = document.createElement("a");
        link.setAttribute("href", encodedUri);
        link.setAttribute("download", "denguard_complete_history.csv");
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        showToast("Download Started!", "success");
    })
    .catch(err => showToast("Export failed.", "error"));
}