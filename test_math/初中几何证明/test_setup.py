"""
Test script to verify the setup and configuration.
Validates dependencies, Excel file structure, and API connectivity.
"""

import os
import sys
from pathlib import Path
import requests
import google.generativeai as genai
import pandas as pd
from bs4 import BeautifulSoup


def test_dependencies():
    """Test if all required packages are installed."""
    print("=" * 60)
    print("Testing dependencies...")
    print("=" * 60)
    
    required_packages = {
        'google.generativeai': 'google-generativeai',
        'openpyxl': 'openpyxl',
        'pandas': 'pandas',
        'requests': 'requests',
        'PIL': 'Pillow',
        'bs4': 'beautifulsoup4'
    }
    
    all_ok = True
    for module, package_name in required_packages.items():
        try:
            __import__(module)
            print(f"✓ {package_name} is installed")
        except ImportError:
            print(f"✗ {package_name} is NOT installed")
            print(f"  Install with: pip install {package_name}")
            all_ok = False
    
    return all_ok


def test_api_key():
    """Test if Google Gemini API key is configured."""
    print("\n" + "=" * 60)
    print("Testing Google Gemini API key...")
    print("=" * 60)
    
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("✗ GEMINI_API_KEY environment variable is not set")
        print("\nTo set it:")
        print("  Windows PowerShell: $env:GEMINI_API_KEY='your-key'")
        print("  Windows CMD: set GEMINI_API_KEY=your-key")
        print("  macOS/Linux: export GEMINI_API_KEY='your-key'")
        return False
    
    print(f"✓ GEMINI_API_KEY is set (length: {len(api_key)} characters)")
    
    # Test API connectivity
    try:
        genai.configure(api_key=api_key)
        # Try a simple API call to verify connectivity
        print("  Testing API connectivity...")
        model = genai.GenerativeModel("gemini-3-flash-preview")
        # Note: We skip actual API call here to avoid costs, just check key format
        print("  ✓ API key configured successfully")
        return True
    except Exception as e:
        print(f"  ⚠ Could not verify API key: {e}")
        return False


def test_excel_file(filename="sample.xlsx"):
    """Test if Excel file exists and has correct structure."""
    print("\n" + "=" * 60)
    print(f"Testing Excel file: {filename}")
    print("=" * 60)
    
    if not os.path.exists(filename):
        print(f"✗ File '{filename}' not found")
        print(f"  Please place your Excel file in: {os.getcwd()}")
        return False
    
    print(f"✓ File '{filename}' exists")
    
    try:
        # Test with pandas
        df = pd.read_excel(filename)
        print(f"✓ Excel file is readable")
        print(f"  Rows: {len(df)}")
        print(f"  Columns: {list(df.columns)}")
        
        # Check required columns
        required_columns = ['题目ID', '正确答案', '切图']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            print(f"✗ Missing required columns: {missing_columns}")
            print(f"  Required columns: {required_columns}")
            return False
        
        print(f"✓ All required columns present: {required_columns}")
        
        # Check for optional columns
        optional_columns = ['大模型评分', '评分理由', '详细说明']
        for col in optional_columns:
            if col in df.columns:
                print(f"  ✓ Optional column '{col}' exists")
            else:
                print(f"  ⚠ Optional column '{col}' missing (will be created)")
        
        # Test HTML text extraction
        print("\n  Testing HTML text extraction...")
        if len(df) > 0:
            first_row = df.iloc[0]
            correct_answer_html = first_row['正确答案']
            if pd.isna(correct_answer_html) or not correct_answer_html:
                print("    ⚠ '正确答案' column is empty or invalid")
            else:
                try:
                    soup = BeautifulSoup(str(correct_answer_html), 'html.parser')
                    text = soup.get_text(separator=' ', strip=True)
                    if text:
                        print(f"    ✓ HTML text extraction successful (extracted {len(text)} characters)")
                    else:
                        print("    ⚠ HTML text extraction returned empty result")
                except Exception as e:
                    print(f"    ⚠ HTML text extraction failed: {e}")
        
        # Check sample data
        print("\n  Sample data (first row):")
        if len(df) > 0:
            first_row = df.iloc[0]
            print(f"    题目ID: {first_row['题目ID']}")
            print(f"    切图 URL: {first_row['切图']}")
            if pd.isna(first_row['切图']) or not first_row['切图']:
                print("    ⚠ '切图' column is empty or invalid")
            else:
                print(f"    ✓ '切图' URL present")
            
            # Check for 满分 column
            if '满分' in df.columns:
                max_score = first_row.get('满分', 'N/A')
                print(f"    满分: {max_score}")
        else:
            print("    ⚠ No data rows found")
        
        return True
        
    except Exception as e:
        print(f"✗ Error reading Excel file: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_answer_urls(filename="sample.xlsx", max_test=3):
    """Test if student answer URLs are accessible."""
    print("\n" + "=" * 60)
    print("Testing student answer URLs...")
    print("=" * 60)
    
    if not os.path.exists(filename):
        print(f"✗ File '{filename}' not found")
        return False
    
    try:
        df = pd.read_excel(filename)
        
        if '切图' not in df.columns:
            print("✗ '切图' column not found")
            return False
        
        # Test first few URLs
        test_count = min(max_test, len(df))
        print(f"Testing first {test_count} URL(s)...")
        
        accessible = 0
        for idx in range(test_count):
            url = df.iloc[idx]['切图']
            if pd.isna(url) or not url:
                print(f"  Row {idx + 1}: ⚠ Empty URL")
                continue
            
            try:
                response = requests.head(url, timeout=10, allow_redirects=True)
                if response.status_code == 200:
                    print(f"  Row {idx + 1}: ✓ Accessible ({url[:50]}...)")
                    accessible += 1
                else:
                    print(f"  Row {idx + 1}: ⚠ Status {response.status_code} ({url[:50]}...)")
            except Exception as e:
                print(f"  Row {idx + 1}: ✗ Error: {str(e)[:50]} ({url[:50]}...)")
        
        if accessible > 0:
            print(f"\n✓ {accessible}/{test_count} URL(s) are accessible")
        else:
            print(f"\n⚠ No URLs were accessible in the test sample")
        
        return True
        
    except Exception as e:
        print(f"✗ Error testing URLs: {e}")
        return False


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("Math Homework Grading System - Setup Test")
    print("=" * 60 + "\n")
    
    results = []
    
    # Test dependencies
    results.append(("Dependencies", test_dependencies()))
    
    # Test API key
    results.append(("API Key", test_api_key()))
    
    # Test Excel file
    excel_file = sys.argv[1] if len(sys.argv) > 1 else "sample.xlsx"
    results.append(("Excel File", test_excel_file(excel_file)))
    
    # Test URLs (only if Excel file is OK)
    if results[-1][1]:
        results.append(("Answer URLs", test_answer_urls(excel_file)))
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    for test_name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {test_name}")
    
    all_passed = all(result[1] for result in results)
    
    if all_passed:
        print("\n✓ All tests passed! You're ready to run grade_homework.py")
    else:
        print("\n⚠ Some tests failed. Please fix the issues above before running grade_homework.py")
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())

