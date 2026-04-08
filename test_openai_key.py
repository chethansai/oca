#!/usr/bin/env python3
"""
Script to test ChatGPT/OpenAI API Key
"""

import os
from openai import OpenAI

# ⬇️ PASTE YOUR API KEY HERE ⬇️
OPENAI_API_KEY = "sk-"  # Replace with your actual key

def test_openai_key():
    """Test if the OpenAI API key is valid"""
    
    # Use hardcoded key, or fall back to environment variable
    api_key = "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"
    
    if not api_key:
        print("❌ Error: OPENAI_API_KEY environment variable not set")
        print("\nTo set it:")
        print("  Windows (PowerShell): $env:OPENAI_API_KEY = 'your-key-here'")
        print("  Windows (CMD): set OPENAI_API_KEY=your-key-here")
        print("  Linux/Mac: export OPENAI_API_KEY='your-key-here'")
        return False
    
    try:
        # Initialize the OpenAI client
        client = OpenAI(api_key=api_key)
        
        print("🔄 Testing OpenAI API key...")
        
        # Make a simple test call
        response = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "user", "content": "Say 'API key is valid!' in exactly those words."}
            ],
            max_tokens=50
        )
        
        # Check if we got a response
        if response and response.choices:
            print("✅ API Key is valid!")
            print(f"\n📝 Response from ChatGPT:")
            print(f"   {response.choices[0].message.content}")
            print(f"\n📊 Usage:")
            print(f"   Tokens used: {response.usage.total_tokens}")
            return True
        else:
            print("❌ Unexpected response format")
            return False
            
    except Exception as e:
        print(f"❌ Error testing API key: {str(e)}")
        if "401" in str(e) or "Unauthorized" in str(e):
            print("   → Invalid or expired API key")
        elif "429" in str(e) or "Rate limit" in str(e):
            print("   → Rate limit exceeded. Try again later.")
        elif "model" in str(e).lower():
            print("   → Model not available or account doesn't have access")
        return False

if __name__ == "__main__":
    print("=" * 50)
    print("OpenAI API Key Tester")
    print("=" * 50 + "\n")
    
    success = test_openai_key()
    
    print("\n" + "=" * 50)
    if success:
        print("Status: ✅ READY TO USE")
    else:
        print("Status: ❌ FAILED - Check configuration")
    print("=" * 50)
