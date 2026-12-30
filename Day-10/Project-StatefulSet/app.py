import os
import re
import smtplib
import sys
import unicodedata
from email.message import EmailMessage

import geonamescache
import mysql.connector
import phonenumbers
from email_validator import EmailNotValidError, validate_email
from flask import Flask, jsonify, redirect, render_template_string, request, url_for

app = Flask(__name__)

# Same defaults as before; override with environment variables / a Kubernetes Secret.
DB_HOST = os.getenv("DB_HOST", "mysql-0.mysql")   # StatefulSet DNS
DB_USER = os.getenv("DB_USER", "root")
DB_PASS = os.getenv("DB_PASS", "rootpass")
DB_NAME = os.getenv("DB_NAME", "appdb")

# Notification email, sent in addition to the MySQL save (see send_enquiry_email).
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
NOTIFY_EMAIL = os.getenv("NOTIFY_EMAIL", "sumeetgaurav@gmail.com")

# Country assumed when a phone number is typed without a +country code.
DEFAULT_PHONE_REGION = os.getenv("DEFAULT_PHONE_REGION", "IN")
# Smallest town accepted as a city: 500, 1000, 5000 or 15000 people.
# Lower values accept more places but use more memory.
CITY_MIN_POPULATION = int(os.getenv("CITY_MIN_POPULATION", "5000"))
MAX_QUESTION_LENGTH = 2000

HTML_FORM = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DevOps Course Enquiry</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            background: #000000;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            position: relative;
            overflow-x: hidden;
        }

        /* Dynamic Background */
        .video-background {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            z-index: 0;
            overflow: hidden;
        }

        .video-background video {
            width: 100%;
            height: 100%;
            object-fit: cover;
            opacity: 0.4;
            transform: scale(1.1);
            animation: slowZoom 20s infinite alternate;
        }

        .overlay {
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            background: radial-gradient(circle at center, rgba(0,0,0,0.3) 0%, rgba(0,0,0,0.8) 100%);
            z-index: 1;
        }

        /* Animated gradient orbs */
        .orb {
            position: fixed;
            width: 600px;
            height: 600px;
            background: radial-gradient(circle at center, rgba(255,45,85,0.15) 0%, transparent 70%);
            border-radius: 50%;
            filter: blur(60px);
            animation: floatOrb 25s infinite ease-in-out;
            z-index: 1;
        }

        .orb-2 {
            left: -200px;
            top: -200px;
            background: radial-gradient(circle at center, rgba(100,210,255,0.12) 0%, transparent 70%);
            animation-delay: -5s;
            width: 800px;
            height: 800px;
        }

        .orb-3 {
            right: -300px;
            bottom: -200px;
            background: radial-gradient(circle at center, rgba(255,200,100,0.1) 0%, transparent 70%);
            animation-delay: -10s;
            width: 700px;
            height: 700px;
        }

        /* Main container */
        .container {
            position: relative;
            z-index: 10;
            width: 90%;
            max-width: 800px;
            margin: 2rem auto;
            animation: fadeInUp 1s ease-out;
        }

        /* Header */
        .site-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 3rem;
            padding: 0 1rem;
        }

        .logo {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .logo svg {
            width: 40px;
            height: 40px;
            filter: drop-shadow(0 4px 6px rgba(0,0,0,0.3));
            transition: transform 0.3s ease;
        }

        .logo svg:hover {
            transform: scale(1.05);
        }

        .logo span {
            color: white;
            font-size: 24px;
            font-weight: 500;
            letter-spacing: 1px;
        }

        .plus-badge {
            background: rgba(255,255,255,0.1);
            backdrop-filter: blur(10px);
            padding: 8px 16px;
            border-radius: 20px;
            color: white;
            font-size: 14px;
            font-weight: 500;
            border: 1px solid rgba(255,255,255,0.2);
            transition: all 0.3s ease;
        }

        .plus-badge:hover {
            background: rgba(255,255,255,0.2);
            border-color: rgba(255,255,255,0.4);
            transform: translateY(-2px);
        }

        /* Hero Section */
        .hero-section {
            margin-bottom: 3rem;
            text-align: center;
        }

        .hero-title {
            color: white;
            font-size: 48px;
            font-weight: 600;
            margin-bottom: 1rem;
            text-shadow: 0 4px 12px rgba(0,0,0,0.5);
            animation: slideDown 0.8s ease-out;
        }

        .hero-subtitle {
            color: rgba(255,255,255,0.7);
            font-size: 20px;
            font-weight: 300;
            margin-bottom: 2rem;
            animation: slideUp 0.8s ease-out 0.2s both;
        }

        /* Enquiry Card */
        .enquiry-card {
            background: rgba(20, 20, 25, 0.7);
            backdrop-filter: blur(20px);
            border-radius: 24px;
            padding: 3rem;
            box-shadow: 0 20px 40px rgba(0,0,0,0.4);
            border: 1px solid rgba(255,255,255,0.1);
            animation: scaleIn 0.6s ease-out 0.3s both;
        }

        .form-title {
            color: white;
            font-size: 28px;
            font-weight: 500;
            margin-bottom: 2rem;
            text-align: center;
        }

        /* Form Groups */
        .form-group {
            margin-bottom: 1.5rem;
            position: relative;
        }

        .form-label {
            display: block;
            color: rgba(255,255,255,0.7);
            font-size: 14px;
            font-weight: 500;
            margin-bottom: 8px;
            letter-spacing: 0.5px;
            transition: color 0.3s ease;
        }

        .form-input {
            width: 100%;
            padding: 16px 20px;
            background: rgba(255,255,255,0.05);
            border: 2px solid rgba(255,255,255,0.1);
            border-radius: 12px;
            color: white;
            font-size: 16px;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            outline: none;
        }

        .form-input:hover {
            background: rgba(255,255,255,0.08);
            border-color: rgba(255,255,255,0.2);
        }

        .form-input:focus {
            background: rgba(255,255,255,0.1);
            border-color: #ff2d55;
            box-shadow: 0 0 0 4px rgba(255,45,85,0.1);
        }

        .form-input::placeholder {
            color: rgba(255,255,255,0.3);
            font-weight: 300;
        }

        textarea.form-input {
            min-height: 150px;
            resize: vertical;
            font-family: inherit;
            line-height: 1.5;
        }

        .form-input.invalid {
            border-color: #ff9f0a;
        }

        .field-error {
            color: #ffb340;
            font-size: 14px;
            margin-top: 8px;
        }

        .field-error:empty {
            display: none;
        }

        .field-hint {
            color: rgba(255,255,255,0.6);
            font-size: 13px;
            margin-top: 8px;
        }

        .error-message {
            background: rgba(255, 159, 10, 0.12);
            border: 1px solid rgba(255, 159, 10, 0.4);
            border-radius: 16px;
            padding: 1.25rem;
            margin-bottom: 2rem;
            color: #ffb340;
            text-align: center;
        }

        /* Submit Button */
        .submit-btn {
            width: 100%;
            padding: 18px 24px;
            background: linear-gradient(135deg, #ff2d55 0%, #ff375f 100%);
            border: none;
            border-radius: 14px;
            color: white;
            font-size: 18px;
            font-weight: 600;
            letter-spacing: 1px;
            cursor: pointer;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            position: relative;
            overflow: hidden;
            margin-top: 1rem;
        }

        .submit-btn::before {
            content: '';
            position: absolute;
            top: 0;
            left: -100%;
            width: 100%;
            height: 100%;
            background: linear-gradient(90deg, transparent, rgba(255,255,255,0.2), transparent);
            transition: left 0.5s ease;
        }

        .submit-btn:hover {
            transform: translateY(-4px);
            box-shadow: 0 16px 24px rgba(255,45,85,0.4);
        }

        .submit-btn:hover::before {
            left: 100%;
        }

        .submit-btn:active {
            transform: translateY(-2px);
            box-shadow: 0 8px 12px rgba(255,45,85,0.4);
        }

        /* Success Message */
        .success-message {
            background: rgba(48, 209, 88, 0.1);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(48, 209, 88, 0.3);
            border-radius: 16px;
            padding: 1.5rem;
            margin-bottom: 2rem;
            color: #30d158;
            text-align: center;
            animation: slideDown 0.5s ease-out;
        }

        /* Featured Content */
        .featured-content {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 1.5rem;
            margin-top: 3rem;
        }

        .feature-item {
            background: rgba(255,255,255,0.05);
            backdrop-filter: blur(10px);
            border-radius: 16px;
            padding: 1.5rem;
            text-align: center;
            transition: all 0.4s cubic-bezier(0.4, 0, 0.2, 1);
            border: 1px solid rgba(255,255,255,0.1);
        }

        .feature-item:hover {
            transform: translateY(-8px) scale(1.02);
            background: rgba(255,255,255,0.08);
            border-color: rgba(255,255,255,0.2);
            box-shadow: 0 16px 32px rgba(0,0,0,0.3);
        }

        .feature-icon {
            font-size: 32px;
            margin-bottom: 1rem;
            display: inline-block;
            animation: pulse 2s infinite;
        }

        .feature-title {
            color: white;
            font-size: 16px;
            font-weight: 600;
            margin-bottom: 0.5rem;
        }

        .feature-desc {
            color: rgba(255,255,255,0.5);
            font-size: 12px;
        }

        /* Animations */
        @keyframes fadeInUp {
            from {
                opacity: 0;
                transform: translateY(30px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        @keyframes slideDown {
            from {
                opacity: 0;
                transform: translateY(-30px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        @keyframes slideUp {
            from {
                opacity: 0;
                transform: translateY(30px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        @keyframes scaleIn {
            from {
                opacity: 0;
                transform: scale(0.95);
            }
            to {
                opacity: 1;
                transform: scale(1);
            }
        }

        @keyframes floatOrb {
            0%, 100% {
                transform: translate(0, 0) scale(1);
            }
            25% {
                transform: translate(-5%, -5%) scale(1.05);
            }
            50% {
                transform: translate(5%, 5%) scale(0.95);
            }
            75% {
                transform: translate(-5%, 5%) scale(1.02);
            }
        }

        @keyframes slowZoom {
            0% {
                transform: scale(1.1);
            }
            100% {
                transform: scale(1.2);
            }
        }

        @keyframes pulse {
            0%, 100% {
                transform: scale(1);
            }
            50% {
                transform: scale(1.1);
            }
        }

        /* Responsive */
        @media (max-width: 768px) {
            .hero-title {
                font-size: 36px;
            }
            
            .hero-subtitle {
                font-size: 18px;
            }
            
            .enquiry-card {
                padding: 2rem;
            }
            
            .featured-content {
                grid-template-columns: 1fr;
            }
        }

        @media (prefers-reduced-motion: reduce) {
            *, *::before {
                animation: none !important;
                transition: none !important;
            }
        }
    </style>
</head>
<body>
    <!-- Dynamic Background -->
    <div class="video-background">
        <video autoplay loop muted playsinline>
            <source src="https://videos.pexels.com/video-files/2103099/2103099-uhd_3840_2160_25fps.mp4" type="video/mp4">
        </video>
    </div>
    
    <!-- Gradient Orbs -->
    <div class="orb"></div>
    <div class="orb orb-2"></div>
    <div class="orb orb-3"></div>
    
    <!-- Overlay -->
    <div class="overlay"></div>

    <!-- Main Container -->
    <div class="container">
        <!-- Header -->
        <div class="site-header">
            <div class="logo">
                <svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
                    <path d="M12 12C10 9 8.5 7.5 6.5 7.5A4.5 4.5 0 0 0 6.5 16.5C8.5 16.5 10 15 12 12C14 9 15.5 7.5 17.5 7.5A4.5 4.5 0 0 1 17.5 16.5C15.5 16.5 14 15 12 12Z" stroke="white" stroke-width="1.8" stroke-linejoin="round"/>
                </svg>
                <span>DevOps Course</span>
            </div>
            <div class="plus-badge">
                ENQUIRY
            </div>
        </div>

        <!-- Hero Section -->
        <div class="hero-section">
            <h1 class="hero-title">DevOps Course Enquiry</h1>
            <p class="hero-subtitle">Have a question about the course? Send it to us here.</p>
        </div>

        {% if submitted %}
        <div class="success-message" role="status">
            ✅ Thank you! Your enquiry has been submitted successfully.
        </div>
        {% endif %}
        {% if form_error %}
        <div class="error-message" role="alert">{{ form_error }}</div>
        {% endif %}

        <!-- Enquiry Card -->
        <div class="enquiry-card">
            <h2 class="form-title">Send Your Enquiry</h2>
            <form method="post" id="enquiry-form" novalidate>
                {% macro error(field) %}
                <div class="field-error" id="{{ field }}-error" aria-live="polite">{{ errors.get(field, "") }}</div>
                {% endmacro %}

                <div class="form-group">
                    <label class="form-label" for="name">NAME</label>
                    <input class="form-input {{ 'invalid' if errors.name }}" type="text" id="name" name="name" value="{{ values.name }}" placeholder="Enter your name" maxlength="100" autocomplete="name" aria-describedby="name-error" required>
                    {{ error("name") }}
                </div>

                <div class="form-group">
                    <label class="form-label" for="email">EMAIL</label>
                    <input class="form-input {{ 'invalid' if errors.email }}" type="email" id="email" name="email" value="{{ values.email }}" placeholder="you@example.com" maxlength="254" autocomplete="email" aria-describedby="email-error" required>
                    {{ error("email") }}
                </div>

                <div class="form-group">
                    <label class="form-label" for="phone">PHONE NUMBER</label>
                    <input class="form-input {{ 'invalid' if errors.phone }}" type="tel" id="phone" name="phone" value="{{ values.phone }}" placeholder="+91 98765 43210" maxlength="30" autocomplete="tel" aria-describedby="phone-error phone-hint" required>
                    {{ error("phone") }}
                    <div class="field-hint" id="phone-hint">Include the country code if you are outside {{ default_country }}.</div>
                </div>

                <div class="form-group">
                    <label class="form-label" for="city">CITY</label>
                    <input class="form-input {{ 'invalid' if errors.city }}" type="text" id="city" name="city" value="{{ values.city }}" placeholder="Start typing your city" maxlength="150" list="city-list" autocomplete="off" aria-describedby="city-error" required>
                    <datalist id="city-list"></datalist>
                    {{ error("city") }}
                </div>

                <div class="form-group">
                    <label class="form-label" for="question">YOUR QUESTION</label>
                    <textarea class="form-input {{ 'invalid' if errors.question }}" id="question" name="question" placeholder="What would you like to know?" maxlength="{{ max_question }}" aria-describedby="question-error question-count" required>
{{ values.question }}</textarea>
                    {{ error("question") }}
                    <div class="field-hint" id="question-count">Maximum {{ max_question }} characters</div>
                </div>

                <button type="submit" class="submit-btn">
                    Submit Enquiry
                </button>
            </form>
        </div>

        <!-- Featured Content -->
        <div class="featured-content">
            <div class="feature-item">
                <span class="feature-icon">⚙️</span>
                <h3 class="feature-title">CI/CD</h3>
                <p class="feature-desc">Build, test and deploy pipelines</p>
            </div>
            <div class="feature-item">
                <span class="feature-icon">📦</span>
                <h3 class="feature-title">Containers</h3>
                <p class="feature-desc">Docker and Kubernetes</p>
            </div>
            <div class="feature-item">
                <span class="feature-icon">☁️</span>
                <h3 class="feature-title">Cloud</h3>
                <p class="feature-desc">Infrastructure as code</p>
            </div>
        </div>
    </div>

    <script>
        const form = document.getElementById("enquiry-form");
        const question = document.getElementById("question");
        const counter = document.getElementById("question-count");
        const cityInput = document.getElementById("city");
        const cityList = document.getElementById("city-list");

        function showError(input, message) {
            document.getElementById(input.id + "-error").textContent = message;
            input.classList.toggle("invalid", Boolean(message));
        }

        // Ask the server to check one field, so the rules live in one place.
        // The server checks everything again on submit.
        async function checkField(input) {
            const value = input.value;
            try {
                const response = await fetch("{{ url_for('validate_field') }}", {
                    method: "POST",
                    body: new URLSearchParams({field: input.name, value: value})
                });
                if (!response.ok) return;
                const result = await response.json();
                if (input.value === value) showError(input, result.error);
            } catch (e) { /* offline: the check on submit still applies */ }
        }

        form.querySelectorAll(".form-input").forEach(function (input) {
            input.addEventListener("change", function () { checkField(input); });
            input.addEventListener("input", function () { showError(input, ""); });
        });

        function updateCounter() {
            counter.textContent = question.value.length + " / " + question.maxLength + " characters";
        }
        question.addEventListener("input", updateCounter);
        updateCounter();

        let cityTimer;
        cityInput.addEventListener("input", function () {
            clearTimeout(cityTimer);
            cityTimer = setTimeout(async function () {
                const query = cityInput.value.trim();
                if (query.length < 2) return;
                try {
                    const response = await fetch("{{ url_for('suggest_cities') }}?q=" + encodeURIComponent(query));
                    const cities = await response.json();
                    if (cityInput.value.trim() !== query) return;
                    cityList.replaceChildren(...cities.map(function (city) {
                        const option = document.createElement("option");
                        option.value = city;
                        return option;
                    }));
                } catch (e) { /* suggestions are optional */ }
            }, 200);
        });

        const firstInvalid = form.querySelector(".invalid");
        if (firstInvalid) firstInvalid.focus();
    </script>
</body>
</html>
"""


# ---------- City lookup (GeoNames data bundled with geonamescache, no API calls) ----------

def normalise(text):
    """Lower-case, strip accents and collapse spaces: 'São  Paulo' -> 'sao paulo'."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.casefold().split())


def load_cities():
    geo = geonamescache.GeonamesCache(min_city_population=CITY_MIN_POPULATION)
    countries = {code: c["name"] for code, c in geo.get_countries().items()}
    country_names = {normalise(name) for name in countries.values()}
    lookup = {}        # normalised city name -> country codes, e.g. "IN" or "IN PK"
    suggestions = []   # (normalised name, "City, Country"), largest cities first

    def add(key, code):
        codes = lookup.get(key)
        if codes is None:
            lookup[key] = code   # one shared string per country keeps memory low
        elif code not in codes.split():
            lookup[key] = f"{codes} {code}"

    cities = sorted(geo.get_cities().values(), key=lambda c: -c["population"])
    for city in cities:
        code = sys.intern(city["countrycode"])
        country = countries.get(code, code)
        key = normalise(city["name"])
        add(key, code)
        suggestions.append((key, f"{city['name']}, {country}"))
        # Other spellings, e.g. Bangalore for Bengaluru. Skip airport-style
        # codes ("BLR") and country names, which also appear in this list.
        for other in city["alternatenames"]:
            other_key = normalise(other)
            if (other.isascii() and len(other_key) <= 3) or other_key in country_names:
                continue
            add(other_key, code)
    return lookup, suggestions, countries


CITY_LOOKUP, CITY_SUGGESTIONS, COUNTRIES = load_cities()


def is_real_city(text):
    """Accept 'Pune' or 'Pune, India'."""
    key = normalise(text)
    if key in CITY_LOOKUP or key.replace(",", "") in CITY_LOOKUP:   # "Washington, D.C."
        return True
    city, _, country = key.rpartition(",")
    codes = CITY_LOOKUP.get(city.strip(), "").split()
    return any(normalise(COUNTRIES.get(code, code)) == country.strip() for code in codes)


# ---------- Validation: each function returns (clean_value, error_message) ----------

def validate_name(value):
    value = " ".join(value.split())
    if not value:
        return value, "Please enter your name."
    if any(c.isnumeric() for c in value):
        return value, "Name cannot contain numbers."
    # Letters (with accents / Indic vowel signs), spaces and . ' - only
    if not all(unicodedata.category(c)[0] in "LM" or c in " .'’-" for c in value):
        return value, "Name can only contain letters, spaces, dots, hyphens and apostrophes."
    if sum(c.isalpha() for c in value) < 2:
        return value, "Please enter your full name."
    if len(value) > 100:
        return value, "Name must be 100 characters or fewer."
    return value, ""


def validate_email_address(value):
    value = value.strip()
    if not value:
        return value, "Please enter your email."
    try:
        return validate_email(value, check_deliverability=False).normalized, ""
    except EmailNotValidError:
        return value, "Please enter a valid email address, like name@example.com."


def validate_phone(value):
    value = value.strip()
    if not value:
        return value, "Please enter your phone number."
    error = "Please enter a valid phone number, with the country code if needed."
    if not re.fullmatch(r"\+?[0-9 ().-]+", value):
        return value, error
    try:
        number = phonenumbers.parse(value, DEFAULT_PHONE_REGION)
    except phonenumbers.NumberParseException:
        return value, error
    if not phonenumbers.is_valid_number(number):
        return value, error
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164), ""


def validate_city(value):
    value = " ".join(value.split())
    if not value:
        return value, "Please enter your city."
    if len(value) > 150 or not is_real_city(value):
        return value, "We couldn't find that city. Try just the city name, or pick one from the list."
    return value, ""


def validate_question(value):
    # Browsers send line breaks as two characters; count them as one.
    value = value.replace("\r\n", "\n").strip()
    if not value:
        return value, "Please enter your question."
    if len(value) > MAX_QUESTION_LENGTH:
        return value, f"Question must be {MAX_QUESTION_LENGTH} characters or fewer."
    return value, ""


VALIDATORS = {
    "name": validate_name,
    "email": validate_email_address,
    "phone": validate_phone,
    "city": validate_city,
    "question": validate_question,
}


# ---------- Database ----------

def get_connection():
    return mysql.connector.connect(
        host=DB_HOST,
        user=DB_USER,
        password=DB_PASS,
        database=DB_NAME,
        charset="utf8mb4",
        connection_timeout=10,
    )


def save_enquiry(enquiry):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS enquiries (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                email VARCHAR(254) NOT NULL,
                phone VARCHAR(20) NOT NULL,
                city VARCHAR(150) NOT NULL,
                question TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) CHARACTER SET utf8mb4
        """)
        cursor.execute(
            "INSERT INTO enquiries (name, email, phone, city, question) "
            "VALUES (%s, %s, %s, %s, %s)",
            tuple(enquiry[field] for field in VALIDATORS),
        )
        conn.commit()
        cursor.close()
    finally:
        conn.close()


# ---------- Email notification ----------

def send_enquiry_email(enquiry):
    if not SMTP_USER or not SMTP_PASS:
        app.logger.warning("SMTP_USER/SMTP_PASS not set; skipping enquiry email")
        return

    message = EmailMessage()
    message["Subject"] = f"New course enquiry from {enquiry['name']}"
    message["From"] = SMTP_USER
    message["To"] = NOTIFY_EMAIL
    message.set_content(
        "A new enquiry was submitted:\n\n"
        f"Name: {enquiry['name']}\n"
        f"Email: {enquiry['email']}\n"
        f"Phone: {enquiry['phone']}\n"
        f"City: {enquiry['city']}\n\n"
        f"Question:\n{enquiry['question']}\n"
    )

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(message)


# ---------- Routes ----------

def render_form(values=None, errors=None, form_error="", submitted=False):
    return render_template_string(
        HTML_FORM,
        values=values or {},
        errors=errors or {},
        form_error=form_error,
        submitted=submitted,
        max_question=MAX_QUESTION_LENGTH,
        default_country=COUNTRIES.get(DEFAULT_PHONE_REGION, DEFAULT_PHONE_REGION),
    )


@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        return render_form(submitted=request.args.get("submitted") == "1")

    values, errors = {}, {}
    for field, validator in VALIDATORS.items():
        values[field], error = validator(request.form.get(field, ""))
        if error:
            errors[field] = error
    if errors:
        return render_form(values, errors, "Please fix the highlighted fields."), 400

    try:
        save_enquiry(values)
    except mysql.connector.Error:
        app.logger.exception("Could not save enquiry")
        return render_form(
            values, form_error="Sorry, we couldn't save your enquiry. Please try again shortly."
        ), 503

    # Best-effort notification: the enquiry is already saved, so an email
    # problem (bad credentials, network blip) must not fail the submission.
    try:
        send_enquiry_email(values)
    except (smtplib.SMTPException, OSError):
        app.logger.exception("Could not send enquiry notification email")

    # Redirect so that refreshing the page doesn't submit the enquiry twice.
    return redirect(url_for("home", submitted=1), code=303)


@app.route("/validate", methods=["POST"])
def validate_field():
    validator = VALIDATORS.get(request.form.get("field"))
    if validator is None:
        return jsonify(error="Unknown field."), 400
    return jsonify(error=validator(request.form.get("value", ""))[1])


@app.route("/cities")
def suggest_cities():
    query = normalise(request.args.get("q", ""))
    matches = []
    if len(query) >= 2:
        for key, label in CITY_SUGGESTIONS:
            if key.startswith(query) and label not in matches:
                matches.append(label)
                if len(matches) == 8:
                    break
    return jsonify(matches)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
