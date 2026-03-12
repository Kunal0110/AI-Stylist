import requests
import time
import sys
import subprocess
import os
import signal

def run_verification():
    # Start server
    print("🚀 Starting server...")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--port", "8011"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    
    # Wait for startup
    time.sleep(5)
    
    try:
        # Check health
        resp = requests.get("http://localhost:8011/health")
        print(f"Health check: {resp.status_code}")
        if resp.status_code != 200:
            print(resp.text)
            return

        # Upload image
        print("📤 Uploading image...")
        with open("test_shirt.jpg", "rb") as f:
            files = {"file": ("test_shirt.jpg", f, "image/jpeg")}
            resp = requests.post("http://localhost:8011/api/wardrobe/upload", files=files, data={"category": "tops"})
            
        if resp.status_code != 200:
            print(f"❌ Upload failed: {resp.status_code}")
            print(resp.text)
            return
            
        data = resp.json()
        item_id = data["id"]
        print(f"✅ Upload successful. ID: {item_id}")
        
        # Poll status
        print("⏳ Polling status...")
        for i in range(30):
            resp = requests.get(f"http://localhost:8011/api/wardrobe/{item_id}/status")
            status_data = resp.json()
            status = status_data["status"]
            print(f"   Status: {status}")
            
            if status in ["analyzed", "completed"]:
                print("✅ Analysis complete!")
                print("   Mask URL:", status_data.get("mask_url")[:50] + "...")
                landmarks = status_data.get("landmarks")
                if landmarks:
                    print("   Landmarks found:", list(landmarks.get("keypoints", {}).keys()))
                break
            
            if status == "failed":
                print("❌ Analysis failed.")
                break
                
            time.sleep(2)
        else:
            print("❌ Timeout waiting for analysis.")

    except Exception as e:
        print(f"❌ Verification error: {e}")
        
    finally:
        print("🛑 Stopping server...")
        os.kill(proc.pid, signal.SIGTERM)

if __name__ == "__main__":
    run_verification()
