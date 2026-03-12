#!/usr/bin/env python3
"""Test script to verify Sprint 0 setup"""

import requests
import json

def test_health():
    """Test health endpoint"""
    print("🔍 Testing /health endpoint...")
    try:
        response = requests.get("http://localhost:8001/health", timeout=5)
        print(f"✅ Status: {response.status_code}")
        print(f"   Response: {json.dumps(response.json(), indent=2)}")
        return True
    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return False

def test_database():
    """Test database connection"""
    print("\n🔍 Testing /api/test-db endpoint...")
    try:
        response = requests.get("http://localhost:8001/api/test-db", timeout=5)
        print(f"✅ Status: {response.status_code}")
        print(f"   Response: {json.dumps(response.json(), indent=2)}")
        return True
    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return False

if __name__ == "__main__":
    print("=" * 60)
    print(" Sprint 0 - Testing FastAPI Server")
    print("=" * 60)
    
    health_ok = test_health()
    db_ok = test_database()
    
    print("\n" + "=" * 60)
    print(" Summary")
    print("=" * 60)
    print(f" Health endpoint: {'✅ PASS' if health_ok else '❌ FAIL'}")
    print(f" Database connection: {'✅ PASS' if db_ok else '❌ FAIL'}")
    
    if health_ok and db_ok:
        print("\n🎉 Sprint 0 backend tests PASSED!")
    else:
        print("\n⚠️  Some tests failed. Check errors above.")
