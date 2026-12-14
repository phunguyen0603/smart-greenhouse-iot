"""
Dataset Generator for Smart Greenhouse Microclimate Monitoring
Generates synthetic agricultural data based on thermodynamic VPD formulas:
- Temperature (T): Celsius
- Relative Humidity (RH): %
- Delta Temperature (delta_T): Rate of change (°C / 5 min)
- Delta Humidity (delta_RH): Rate of change (% / 5 min)

Classes:
- 0: OPTIMAL (Cân bằng vi khí hậu nhà kính nhiệt đới: T 20-32°C, RH 45-85%, VPD 0.45-1.80 kPa)
- 1: HEAT_STRESS_DRY (Quá nhiệt T > 33°C, khô hạn gắt RH < 42% / VPD > 1.80 kPa, hoặc sốc tăng nhiệt đột ngột)
- 2: DISEASE_MOLD_RISK (Quá ẩm RH > 88%, nguy cơ đọng sương và nấm bệnh/mốc, VPD < 0.45 kPa)
"""

import os
import math
import random
import csv

def calculate_vpd(temp_c, rh_percent):
    """
    Calculate Vapor Pressure Deficit (VPD) in kPa:
    VPsat = 0.61078 * exp((17.27 * T) / (T + 237.3))
    VPD = VPsat * (1 - RH / 100)
    """
    vp_sat = 0.61078 * math.exp((17.27 * temp_c) / (temp_c + 237.3))
    vpd = vp_sat * (1.0 - (rh_percent / 100.0))
    return max(0.0, vpd)

def generate_sample(target_class):
    if target_class == 0:  # OPTIMAL
        while True:
            temp = random.uniform(19.5, 32.5)
            rh = random.uniform(44.5, 86.0)
            if 0.45 <= calculate_vpd(temp, rh) <= 1.80:
                break
        delta_t = random.uniform(-0.55, 0.55)
        delta_rh = random.uniform(-1.4, 1.4)
    elif target_class == 1:  # HEAT_STRESS_DRY
        mode = random.choice(["overheat", "extreme_dry", "hot_and_dry", "dynamic_surge"])
        if mode == "overheat":
            temp = random.uniform(32.5, 44.0)
            rh = random.uniform(28.0, 78.0)
            delta_t = random.uniform(-0.1, 2.0)
            delta_rh = random.uniform(-2.5, 0.2)
        elif mode == "extreme_dry":
            while True:
                temp = random.uniform(23.5, 32.8)
                rh = random.uniform(18.0, 44.5)
                if calculate_vpd(temp, rh) > 1.75 or rh < 44.0:
                    break
            delta_t = random.uniform(-0.1, 1.5)
            delta_rh = random.uniform(-2.5, 0.2)
        elif mode == "dynamic_surge":
            temp = random.uniform(25.5, 32.5)
            rh = random.uniform(44.5, 78.0)
            delta_t = random.uniform(0.85, 2.6)
            delta_rh = random.uniform(-3.6, -0.9)
        else:
            temp = random.uniform(32.5, 44.0)
            rh = random.uniform(18.0, 52.0)
            delta_t = random.uniform(0.1, 2.5)
            delta_rh = random.uniform(-3.5, 0.0)
    else:  # DISEASE_MOLD_RISK
        while True:
            temp = random.uniform(10.0, 32.0)
            rh = random.uniform(86.0, 99.5)
            if rh >= 86.0 or calculate_vpd(temp, rh) < 0.48:
                break
        delta_t = random.uniform(-2.0, 0.4)
        delta_rh = random.uniform(-0.2, 3.0)

    # Add realistic DHT20 datasheet measurement noise (~±0.5°C, ±2-3% RH) & finite-difference drift
    temp += random.gauss(0, 0.55)
    rh += random.gauss(0, 2.2)
    delta_t += random.gauss(0, 0.18)
    delta_rh += random.gauss(0, 0.55)
    rh = max(10.0, min(100.0, rh))

    vpd = calculate_vpd(temp, rh)
    return round(temp, 2), round(rh, 2), round(delta_t, 2), round(delta_rh, 2), round(vpd, 3), target_class

def generate_dataset(output_path, num_samples=3000, seed=42):
    random.seed(seed)
    samples_per_class = num_samples // 3
    data = []

    for c in [0, 1, 2]:
        for _ in range(samples_per_class):
            data.append(generate_sample(c))

    # Shuffle dataset
    random.shuffle(data)

    with open(output_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["temp", "humidity", "delta_temp", "delta_humidity", "vpd", "label"])
        for row in data:
            writer.writerow(row)

    print(f"Generated {len(data)} samples saved to: {output_path}")

if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    output_file = os.path.join(base_dir, "greenhouse_sensor_data.csv")
    generate_dataset(output_file, 3000)
