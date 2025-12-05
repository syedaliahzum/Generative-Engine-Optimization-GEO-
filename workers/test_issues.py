#!/usr/bin/env python3
"""Test script for verifying API issues are fixed."""

import requests
import json
import sys

def test_platform_endpoint(api_url, token):
    """Test Issue 1: /api/v1/tracking/platform/{product_id}/{platform}"""
    print("\n=== Testing Issue 1: Platform Endpoint ===")

    headers = {'Authorization': f'Bearer {token}'}

    # Test with a valid product_id and platform
    resp = requests.get(f'{api_url}/api/v1/tracking/platform/135/chatgpt', headers=headers)

    if resp.status_code == 200:
        print("✅ Platform endpoint WORKING")
        return True
    else:
        print(f"❌ Platform endpoint FAILED: {resp.status_code}")
        error_data = resp.json() if resp.text else {}
        print(f"   Error: {error_data.get('message', resp.text[:200])}")
        return False

def test_prompt_templates(api_url, token):
    """Test Issue 2: /api/v1/prompts/templates/generate"""
    print("\n=== Testing Issue 2: Prompt Templates ===")

    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }

    # Test template generation
    payload = {
        "product_id": 135,
        "industry": "technology",
        "target_audience": "startups"
    }

    resp = requests.post(f'{api_url}/api/v1/prompts/templates/generate',
                         headers=headers, json=payload)

    if resp.status_code == 200:
        print("✅ Prompt templates WORKING")
        return True
    else:
        print(f"❌ Prompt templates FAILED: {resp.status_code}")
        error_data = resp.json() if resp.text else {}
        print(f"   Error: {error_data.get('message', resp.text[:200])}")
        return False

def test_recommendation_update(api_url, token):
    """Test Issue 3: /api/v1/optimization/recommendations/{id}/status"""
    print("\n=== Testing Issue 3: Recommendation Status Update ===")

    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }

    # First, get list of recommendations
    list_resp = requests.get(f'{api_url}/api/v1/optimization/recommendations/135',
                             headers=headers)

    if list_resp.status_code != 200:
        print("   Cannot test - no recommendations found")
        return None

    recommendations = list_resp.json()
    if not recommendations or len(recommendations) == 0:
        print("   Cannot test - no recommendations available")
        return None

    # Test updating the first recommendation's status
    rec_id = recommendations[0]['id']
    original_status = recommendations[0].get('status', 'pending')
    new_status = 'completed' if original_status != 'completed' else 'in_progress'

    # Update status
    update_resp = requests.put(
        f'{api_url}/api/v1/optimization/recommendations/{rec_id}/status',
        headers=headers,
        json={'status': new_status}
    )

    if update_resp.status_code != 200:
        print(f"❌ Status update FAILED: {update_resp.status_code}")
        error_data = update_resp.json() if update_resp.text else {}
        print(f"   Error: {error_data.get('message', update_resp.text[:200])}")
        return False

    # Verify the update
    verify_resp = requests.get(f'{api_url}/api/v1/optimization/recommendations/135',
                              headers=headers)

    if verify_resp.status_code == 200:
        updated_recs = verify_resp.json()
        updated_rec = next((r for r in updated_recs if r['id'] == rec_id), None)

        if updated_rec and updated_rec.get('status') == new_status:
            print(f"✅ Recommendation status update WORKING")
            print(f"   Changed from '{original_status}' to '{new_status}'")
            return True
        else:
            print(f"❌ Status update FAILED - not persisted")
            print(f"   Expected: '{new_status}', Got: '{updated_rec.get('status') if updated_rec else 'N/A'}'")
            return False

    return False

def main():
    # Test against local API
    api_url = 'http://localhost:8000'

    print("=== Testing API Issues Locally ===")

    # Login first
    login_resp = requests.post(f'{api_url}/api/v1/auth/login', json={
        'email': 'test@example.com',
        'password': 'Test123!@#'
    })

    if login_resp.status_code != 200:
        print(f"Login failed: {login_resp.status_code}")
        sys.exit(1)

    token = login_resp.json()['access_token']
    print("Login successful")

    # Run tests
    results = {
        'platform': test_platform_endpoint(api_url, token),
        'templates': test_prompt_templates(api_url, token),
        'recommendations': test_recommendation_update(api_url, token)
    }

    # Summary
    print("\n=== TEST SUMMARY ===")
    for test_name, result in results.items():
        if result is True:
            print(f"✅ {test_name}: PASSED")
        elif result is False:
            print(f"❌ {test_name}: FAILED")
        else:
            print(f"⚠️  {test_name}: SKIPPED")

if __name__ == '__main__':
    main()