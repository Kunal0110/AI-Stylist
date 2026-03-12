"""
Get a Supabase JWT for load testing.
Usage: python get_test_token.py --email you@example.com --password yourpassword
Saves token to .test_token for use with load_test.py
"""
import os
import argparse
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

parser = argparse.ArgumentParser()
parser.add_argument("--email", required=True, help="Your Supabase test account email")
parser.add_argument("--password", required=True, help="Your Supabase test account password")
args = parser.parse_args()

client = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
res = client.auth.sign_in_with_password({"email": args.email, "password": args.password})
token = res.session.access_token

with open(".test_token", "w") as f:
    f.write(token)

print(f"✅ Token saved to .test_token")
print(f"   User: {res.user.email}")
print(f"\nNow run:")
print(f'   python load_test.py --url http://localhost:8000 --users 20 --duration 15 --env local --token "$(cat .test_token)"')
