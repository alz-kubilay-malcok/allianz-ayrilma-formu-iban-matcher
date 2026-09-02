import os
import base64
import requests
import json
import mimetypes
from tqdm import tqdm
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
 
# --- CONFIGURATION ---
API_URL = "http://10.70.6.60:8017/predict"  # Update if your service runs elsewhere
DISTANCE_THRESHOLD = 2                     # Match your service's default
BASE_PATH = "../leaving_forms_iban_matching/docs"                  # Directory containing your 6 folders
MAX_WORKERS = 5                          # Number of parallel requests
 
# Define test scenarios: Folder Name -> {Target JSON Key, Expected Boolean Value}
SCENARIOS = {
    # "İşveren Aynı Iban": {"target_key": "isveren_iban_match", "expected": True},
    # "İşveren Farklı Iban": {"target_key": "isveren_iban_match", "expected": False},
    # "İşveren Iban Yok": {"target_key": "isveren_iban_match", "expected": False},
    "Bireysel Aynı Iban": {"target_key": "iban_match", "expected": True},
    "Bireysel Farklı Iban": {"target_key": "iban_match", "expected": False},
    "Kurumsal Aynı Iban": {"target_key": "iban_match", "expected": True},
    "Kurumsal Farklı Iban": {"target_key": "iban_match", "expected": False},
}
# ---------------------
 
def file_to_base64(file_path):
    """Reads a file and converts it to a data URI base64 string."""
    mime_type, _ = mimetypes.guess_type(file_path)
    if not mime_type:
        # Fallback for common types if standard guessing fails
        ext = os.path.splitext(file_path)[1].lower()
        if ext == '.pdf': mime_type = 'application/pdf'
        elif ext in ['.jpg', '.jpeg']: mime_type = 'image/jpeg'
        elif ext == '.png': mime_type = 'image/png'
        else: mime_type = 'application/octet-stream'
 
    with open(file_path, "rb") as f:
        encoded_data = base64.b64encode(f.read()).decode('utf-8')
    return f"data:{mime_type};base64,{encoded_data}"
 
def process_single_file(filename, folder_path, config):
    """Process a single file and return the result dict."""
    file_path = os.path.join(folder_path, filename)
    try:
        b64_string = file_to_base64(file_path)
        payload = {
            "file_base64": b64_string,
            "distance_threshold": DISTANCE_THRESHOLD,
            "debug": True,
            "reference_key": file_path
        }
        response = requests.post(API_URL, json=payload, timeout=120)
        if response.status_code == 200:
            data = response.json()
            output = data.get("output", {})
            actual_value = output.get(config["target_key"])
            is_correct = (actual_value == config["expected"])
            if is_correct:
                return {"file": filename, "correct": True}
            else:
                return {
                    "file": filename,
                    "correct": False,
                    "detail": {
                        "file": filename,
                        "status": "FAIL",
                        "actual": actual_value,
                        "expected": config["expected"],
                        "full_response": output
                    }
                }
        else:
            return {
                "file": filename,
                "error": True,
                "detail": {"file": filename, "status": f"HTTP Error {response.status_code}"}
            }
    except Exception as e:
        return {
            "file": filename,
            "error": True,
            "detail": {"file": filename, "status": f"Exception: {str(e)}"}
        }

def test_scenario(scenario_name, config):
    folder_path = os.path.join(BASE_PATH, scenario_name)
    if not os.path.exists(folder_path):
        print(f"⚠️ Warning: Folder not found: {folder_path}")
        return None
 
    files = [f for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path, f)) and not f.startswith('.')]
    # files = [f for f in files if f=="file (6).pdf"]
    # print("dosyalar ", files)
    results = {
        "total": len(files),
        "correct": 0,
        "failed_req": 0,
        "details": []
    }
 
    print(f"\n📂 Testing Scenario: {scenario_name} (Expected {config['target_key']}={config['expected']})")
 
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(process_single_file, filename, folder_path, config): filename
            for filename in files
        }
        for future in tqdm(as_completed(futures), total=len(futures), desc="Processing files"):
            result = future.result()
            if result.get("correct"):
                results["correct"] += 1
            elif result.get("error"):
                results["failed_req"] += 1
                results["details"].append(result["detail"])
            else:
                results["details"].append(result["detail"])

    return results
 
def main():
    print(f"🚀 Starting Performance Test against {API_URL}")
    summary_metrics = {}
    output_file = "results_summary.txt"

    with open(output_file, "w", encoding="utf-8") as f:
        f.write(f"🚀 Starting Performance Test against {API_URL}\n\n")

        for scenario_name, config in SCENARIOS.items():
            scenario_results = test_scenario(scenario_name, config)
            if scenario_results:
                accuracy = (scenario_results["correct"] / scenario_results["total"] * 100) if scenario_results["total"] > 0 else 0
                summary_metrics[scenario_name] = {
                    "accuracy": accuracy,
                    "total": scenario_results["total"],
                    "correct": scenario_results["correct"],
                    "errors": scenario_results["failed_req"]
                }

                # Detaylı hataları kaydet (opsiyonel)
                if scenario_results["details"]:
                    fail_file = f"failures_{scenario_name.replace(' ', '_')}.json"
                    with open(fail_file, "w", encoding='utf-8') as ff:
                        json.dump(scenario_results["details"], ff, ensure_ascii=False, indent=2)

                # Metin dosyasına yaz
                f.write(f"📂 Scenario: {scenario_name}\n")
                f.write(f"  Expected: {config['target_key']} = {config['expected']}\n")
                f.write(f"  Accuracy: {accuracy:.2f}%\n")
                f.write(f"  Total Files: {scenario_results['total']}\n")
                f.write(f"  Correct: {scenario_results['correct']}\n")
                f.write(f"  Errors: {scenario_results['failed_req']}\n\n")

        # Genel özeti yaz
        f.write("📊 --- FINAL TEST SUMMARY --- 📊\n")
        f.write(f"{'Scenario':<30} | {'Accuracy':<10} | {'Total':<8} | {'Correct':<8} | {'Errors':<8}\n")
        f.write("-" * 75 + "\n")
        for scenario, metrics in summary_metrics.items():
            acc_str = f"{metrics['accuracy']:.2f}%"
            f.write(f"{scenario:<30} | {acc_str:<10} | {metrics['total']:<8} | {metrics['correct']:<8} | {metrics['errors']:<8}\n")
        f.write("-" * 75 + "\n")

    print(f"\n✅ Test sonuçları '{output_file}' dosyasına kaydedildi.")
 
if __name__ == "__main__":
    main()