// index.html -> app.js
// picks mood, asks for geolocation, posts to /api/get_spots, stores result and redirects to /result

document.querySelectorAll('.mood-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    const mood = btn.dataset.mood;
    // request geolocation
    if (navigator.geolocation) {
      btn.disabled = true;
      btn.textContent = 'Locating...';
      navigator.geolocation.getCurrentPosition(pos => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;

        // include the selected radius (if present)
        const radiusEl = document.getElementById('radiusSelect');
        const radiusVal = radiusEl ? parseInt(radiusEl.value, 10) : undefined;
        const payload = { mood, lat, lng, radius: radiusVal };

        fetch('/api/get_spots', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        })
        .then(r => r.json())
        .then(data => {
          if (data.error) {
            alert('Error: ' + (data.error || 'Unknown'));
            btn.disabled = false;
            btn.textContent = btn.dataset.mood + ' (try again)';
            return;
          }
          // store the response and meta so result page can render
          localStorage.setItem('placesResult', JSON.stringify(data));
          localStorage.setItem('moodMeta', JSON.stringify(payload));
          window.location.href = '/result';
        })
        .catch(err => {
          console.error(err);
          alert('Network error — try again.');
          btn.disabled = false;
          btn.textContent = btn.dataset.mood;
        });
      }, err => {
        // if user denies geolocation, fall back to manual prompt
        const fallback = prompt('Could not get location automatically. Enter city or "lat,lng":');
        if (!fallback) {
          btn.disabled = false;
          btn.textContent = btn.dataset.mood;
          return;
        }
        let latlng;
        if (fallback.indexOf(',') > -1) {
          const parts = fallback.split(',').map(s=>s.trim());
          latlng = { lat: parseFloat(parts[0]), lng: parseFloat(parts[1]) };
        } else {
            // geocode with Geoapify (lightweight)
            fetch(`https://api.geoapify.com/v1/geocode/search?text=${encodeURIComponent(fallback)}&format=json&limit=1&apiKey=${encodeURIComponent(window.__GEO_KEY || '')}`)
          .then(r => r.json()).then(res => {
            if (res.features && res.features.length) {
              const p = res.features[0].properties;
              latlng = { lat: p.lat, lng: p.lon };
              // proceed with request below
                doPost(mood, latlng.lat, latlng.lng, btn);
            } else {
              alert('Could not resolve location text.');
              btn.disabled = false;
              btn.textContent = btn.dataset.mood;
            }
          }).catch(e=>{
            alert('Geocoding failed.');
            btn.disabled = false;
            btn.textContent = btn.dataset.mood;
          });
          return;
        }
        doPost(mood, latlng.lat, latlng.lng, btn);
      }, { timeout: 10000 });
    } else {
      alert('Geolocation not supported by browser.');
    }
  });
});

function doPost(mood, lat, lng, btn) {
  // read selected radius at the time of the POST
  const radiusEl = document.getElementById('radiusSelect');
  const radiusVal = radiusEl ? parseInt(radiusEl.value, 10) : undefined;
  const payload = { mood, lat, lng, radius: radiusVal };
  fetch('/api/get_spots', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload)
  }).then(r => r.json()).then(data => {
    if (data.error) { alert(data.error); btn.disabled=false; btn.textContent=btn.dataset.mood; return; }
    localStorage.setItem('placesResult', JSON.stringify(data));
    localStorage.setItem('moodMeta', JSON.stringify(payload));
    window.location.href = '/result';
  }).catch(e => {
    console.error(e);
    alert('Network error');
    btn.disabled=false; btn.textContent=btn.dataset.mood;
  });
}
