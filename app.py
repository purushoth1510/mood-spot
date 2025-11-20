import os
from flask import Flask, request, jsonify, render_template
import requests
import math
from dotenv import load_dotenv

load_dotenv()
GEO_KEY = os.getenv("GEO_KEY")  # set this in your .env

app = Flask(__name__, static_folder='static', template_folder='templates')

# Mood -> Geoapify categories (more inclusive)
MOOD_CATEGORIES = {
    "happy": "catering.entertainment,catering.cafe,culture.museum,tourism.theme_park,leisure.park",
    "calm": "leisure.park,leisure.nature_reserve,leisure.beach,amenity.place_of_worship",
    "romantic": "tourism.attraction,accommodation.hotel,catering.restaurant,leisure.park",
    "adventurous": "sport,leisure.water_sport,tourism.attraction,tourism.hiking",
    "sad": "catering.cafe,bookstore,leisure.park"  # quiet spots
}

# Alternative/broader category sets to try when initial query returns few results.
MOOD_ALTERNATIVES = {
    "happy": [
        # try common shopping/general categories to include malls
        "shopping,commercial.shopping,shopping.mall,retail",
        # broader entertainment/food mix
        "catering.entertainment,catering.restaurant,catering.cafe"
    ],
    "calm": ["leisure.park,leisure.beach,leisure.nature_reserve"],
    "romantic": ["tourism.attraction,leisure.park,accommodation.hotel"],
    "adventurous": ["tourism.hiking,sport,leisure.water_sport"],
    "sad": ["catering.cafe,bookstore,leisure.park"]
}

# radius ~60000 meters (~1 hour by car in open road approximation)
SEARCH_RADIUS_METERS = 60000
RESULT_LIMIT = 30


def _generate_fallback_features(lat, lng, names, radius_m):
    """Generate fallback GeoJSON features spread within radius_m around lat/lng."""
    features = []
    if radius_m <= 0:
        radius_m = SEARCH_RADIUS_METERS
    radius_km = radius_m / 1000.0
    # degrees per km approximations
    deg_per_km_lat = 1.0 / 111.0
    lat_rad = math.radians(lat)
    deg_per_km_lng = 1.0 / (111.0 * max(0.0001, math.cos(lat_rad)))
    n = len(names)
    for i, nm in enumerate(names):
        # distribute points around a circle with varying radius fraction
        angle = 2 * math.pi * i / max(1, n)
        frac = (i + 1) / (n + 1)
        offset_km = radius_km * (0.4 + 0.6 * frac)  # between 40% and 100% of radius
        dx_km = offset_km * math.cos(angle)
        dy_km = offset_km * math.sin(angle)
        delta_lat = dy_km * deg_per_km_lat
        delta_lng = dx_km * deg_per_km_lng
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lng + delta_lng, lat + delta_lat]},
            "properties": {"name": nm, "formatted": nm + " — sample fallback", "category": "fallback"}
        })
    return features

@app.route("/")
def home():
    # index shows mood buttons and hero
    # pass the GEO_KEY to the frontend so client-side geocoding fallback works
    return render_template("index.html", GEO_KEY=GEO_KEY or "")

@app.route("/result")
def result_page():
    return render_template("result.html")

@app.route("/api/get_spots", methods=["POST"])
def get_spots():
    """
    Expects JSON: { mood: "happy", lat: float, lng: float }
    Returns Geoapify places JSON subset.
    """
    if not GEO_KEY:
        return jsonify({"error": "Missing API key. Set GEO_KEY in .env"}), 500

    data = request.get_json(force=True)
    mood = data.get("mood")
    lat = data.get("lat")
    lng = data.get("lng")

    if not mood or lat is None or lng is None:
        return jsonify({"error": "Missing parameters"}), 400

    # allow client to override the radius (meters); validate and cap
    try:
        radius = int(data.get("radius", SEARCH_RADIUS_METERS))
    except Exception:
        radius = SEARCH_RADIUS_METERS
    # enforce sensible bounds (1 km - 200 km)
    MIN_RADIUS = 1000
    MAX_RADIUS = 200000
    if radius < MIN_RADIUS:
        radius = MIN_RADIUS
    if radius > MAX_RADIUS:
        radius = MAX_RADIUS

    # normalize mood and pick categories; fall back to "happy" if unknown
    mood = str(mood).lower().strip()
    categories = MOOD_CATEGORIES.get(mood, MOOD_CATEGORIES["happy"])

    base_url = "https://api.geoapify.com/v2/places"
    params = {
        "categories": categories,
        "filter": f"circle:{lng},{lat},{radius}",
        "limit": RESULT_LIMIT,
        "apiKey": GEO_KEY,
    }

    try:
        # use params so requests will correctly encode values
        resp = requests.get(base_url, params=params, timeout=10)
        # if Geoapify rejects the categories (400), try a broader query without categories
        if resp.status_code == 400:
            resp = requests.get(base_url, params={
                "filter": params["filter"],
                "limit": params["limit"],
                "apiKey": GEO_KEY,
            }, timeout=10)

        resp.raise_for_status()
        places = resp.json()
        # If we got results but too few, try broader alternative categories for this mood
        try:
            features = places.get("features", [])
            # count valid named features after basic filtering
            valid = [f for f in features if f.get("properties", {}).get("name")]
            MIN_ACCEPTED = 5
            if len(valid) < MIN_ACCEPTED:
                alt_list = MOOD_ALTERNATIVES.get(mood, [])
                for alt in alt_list:
                    app.logger.debug("Trying alternative categories for mood %s: %s", mood, alt)
                    alt_params = {
                        "categories": alt,
                        "filter": params["filter"],
                        "limit": params["limit"],
                        "apiKey": GEO_KEY,
                    }
                    try:
                        alt_resp = requests.get(base_url, params=alt_params, timeout=10)
                        if alt_resp.status_code == 400:
                            continue
                        alt_resp.raise_for_status()
                        alt_places = alt_resp.json()
                        alt_features = [f for f in alt_places.get("features", []) if f.get("properties", {}).get("name")]
                        if len(alt_features) >= MIN_ACCEPTED:
                            places = alt_places
                            break
                        # otherwise continue to next alternative
                    except Exception as _:
                        # ignore and continue trying other alternatives
                        continue
        except Exception:
            # defensive: ignore alternative logic errors and proceed with original places
            pass
    except Exception as e:
        # Log the error and return a friendly fallback so the frontend can still show results.
        app.logger.warning("Places API failed: %s", e)
        # create simple fallback features near the supplied coordinates (respecting radius)
        fallback_names = {
            "happy": ["Sunny Cafe", "Joy Plaza"],
            "calm": ["Zen Garden", "Riverside Trail"],
            "romantic": ["Sunset Viewpoint", "Rooftop Bar"],
            "adventurous": ["Adventure Park", "Rock Climbing Gym"],
            "sad": ["Quiet Corner Cafe", "The Blues Bar"],
        }
        names = fallback_names.get(mood, fallback_names["happy"])
        fallback_features = _generate_fallback_features(lat, lng, names, radius)
        # return 200 with a warning field so the frontend can still render results
        return jsonify({"features": fallback_features, "warning": "Places API request failed: " + str(e), "used_radius": radius}), 200

    # Basic filtering: remove places without names
    features = places.get("features", [])
    features = [f for f in features if f.get("properties", {}).get("name")]
    places["features"] = features

    # If the external Places API returned no results, provide a small
    # local fallback so the UI can show something for each mood.
    if not features:
        fallback_names = {
            "happy": ["Sunny Cafe", "Joy Plaza"],
            "calm": ["Zen Garden", "Riverside Trail"],
            "romantic": ["Sunset Viewpoint", "Rooftop Bar"],
            "adventurous": ["Adventure Park", "Rock Climbing Gym"],
            "sad": ["Quiet Corner Cafe", "The Blues Bar"],
        }
        names = fallback_names.get(mood, fallback_names["happy"])
        fallback_features = _generate_fallback_features(lat, lng, names, radius)
        places = {"features": fallback_features, "warning": "No places found — showing local samples", "used_radius": radius}

    return jsonify(places)


if __name__ == "__main__":
    # For development; set host='0.0.0.0' when exposing to LAN
    app.run(debug=True)
