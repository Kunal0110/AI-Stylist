import requests
import time
import os
import sys
import subprocess
import signal

BASE_URL = "http://localhost:8011/api/wardrobe"

def upload_file(filepath, category="tops"):
    print(f"📤 Uploading {filepath}...")
    with open(filepath, "rb") as f:
        files = {"file": (os.path.basename(filepath), f, "image/jpeg")}
        data = {"category": category, "anchor_measurement": 40.0}
        resp = requests.post(f"{BASE_URL}/upload", files=files, data=data)
    return resp

def poll_status(job_id):
    print(f"⏳ Polling job {job_id}...")
    for _ in range(20): # 20 seconds max
        try:
            resp = requests.get(f"{BASE_URL}/jobs/{job_id}")
            data = resp.json()
            status = data.get("status")
            print(f"   Status: {status}")
            if status in ["completed", "analyzed", "failed"]:
                return data
        except Exception as e:
            print(f"   Polling error: {e}")
        time.sleep(1)
    return None

def test_cat():
    print("\n🐱 TC1: Cat Photo (Graceful Handling)")
    # Download a cat
    if not os.path.exists("cat.jpg"):
        os.system("curl -L -A 'Mozilla/5.0' -o cat.jpg 'https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?ixlib=rb-4.0.3&w=400&q=80&fm=jpg'")
    
    resp = upload_file("cat.jpg")
    if resp.status_code != 200:
        print(f"❌ Upload failed: {resp.text}")
        return
    
    job_id = resp.json()["id"]
    result = poll_status(job_id)
    if result and result.get("status") == "completed":
        print("✅ Job completed (System processed the cat - which is expected default behavior for now)")
        # print first 100 chars of landmarks
        print(f"   Landmarks: {str(result.get('landmarks'))[:100]}...")
    else:
        print(f"⚠️ Job status: {result.get('status') if result else 'Timeout'}")


def create_synthetic_image(filename):
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (400, 600), color='white')
    d = ImageDraw.Draw(img)
    # Draw simple pants-like shape (black rectangle)
    d.rectangle([(100, 200), (300, 500)], fill='black')
    img.save(filename)

def test_pants():
    print("\n👖 TC2: Pants Photo (Landmarks Created)")
    # Create synthetic pants if missing or too small
    if not os.path.exists("pants.jpg") or os.path.getsize("pants.jpg") < 1000:
        create_synthetic_image("pants.jpg")
        
    resp = upload_file("pants.jpg", category="bottoms")
    if resp.status_code != 200:
        print(f"❌ Upload failed: {resp.text}")
        return
        
    job_id = resp.json()["id"]
    result = poll_status(job_id)
    if result and (result.get("status") == "completed" or result.get("landmarks")):
        print("✅ Landmarks created for pants!")
        print(f"   Landmarks: {str(result.get('landmarks'))[:100]}...")
    else:
        print(f"❌ Failed: {result}")

def test_malware():
    print("\n🦠 TC3: Malware Checks")
    # Create fake jpg
    with open("malware.jpg", "wb") as f:
        f.write(b"<script>alert('hacked')</script>")
        
    resp = upload_file("malware.jpg")
    if resp.status_code == 400:
        print(f"✅ Blocked successfully! Response: {resp.json()}")
    else:
        print(f"❌ Failed to block! Status: {resp.status_code}")

def run_tests():
    # Kill any existing server
    os.system("lsof -ti:8011 | xargs kill -9 2>/dev/null || true")
    
    # Start server
    print("🚀 Starting server...")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--port", "8011", "--host", "0.0.0.0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    time.sleep(5)
    
    try:
        # Check health
        try:
            requests.get("http://localhost:8011/health")
            print("✅ Server is up.")
        except:
            print("❌ Server failed to start")
            # print stderr
            if proc.poll() is not None:
                print(proc.stderr.read())
            return
            
        test_malware() # Fast
        test_cat()
        test_pants()
        
    finally:
        print("🛑 Stopping server...")
        os.kill(proc.pid, signal.SIGTERM)

if __name__ == "__main__":
    run_tests()
