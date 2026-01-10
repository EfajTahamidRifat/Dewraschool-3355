#!/usr/bin/env python3
"""
Script to fix the before_first_request deprecation issue in Flask 2.3+
Run this script in the same directory as your app.py file
"""

import re
import sys
import os

def fix_app_py():
    file_path = 'app.py'
    
    if not os.path.exists(file_path):
        print(f"❌ Error: {file_path} not found!")
        return False
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if the issue exists
    if '@app.before_first_request' not in content:
        print("✅ No @app.before_first_request found. Your file is already fixed.")
        return True
    
    print("🔧 Fixing @app.before_first_request deprecation issue...")
    
    # Pattern to find the initialize_system function
    pattern = r'(@app\.before_first_request\s*\n)?def initialize_system\(\):(.*?)(?=\n# ============= ERROR HANDLERS =============|\n# ============= STATIC FILES =============|\n# ============= MAIN =============|\nif __name__ == \'__main__\':)'
    
    # Find the function
    match = re.search(pattern, content, re.DOTALL)
    
    if not match:
        print("❌ Could not find initialize_system function")
        return False
    
    before_request_line = match.group(1) or ""
    function_body = match.group(2)
    
    print(f"📝 Found function with decorator: {bool(before_request_line)}")
    
    # Remove the decorator and extract the function
    fixed_function = f"def initialize_system():{function_body}"
    
    # Replace in content
    content = content.replace(f"{before_request_line}def initialize_system():{function_body}", fixed_function)
    
    # Now find the main block and add initialize_system call
    main_pattern = r'(if __name__ == \'__main__\':)(.*?)(app\.run\(.*?\))'
    main_match = re.search(main_pattern, content, re.DOTALL)
    
    if main_match:
        main_declaration = main_match.group(1)
        main_body = main_match.group(2)
        app_run = main_match.group(3)
        
        # Check if initialize_system is already called
        if 'initialize_system()' not in main_body:
            # Add initialize_system call after db.create_all() or at the beginning
            if '# Create database tables' in main_body:
                # Replace that section
                db_tables_pattern = r'(# Create database tables\n\s*with app\.app_context\(\):\n\s*db\.create_all\(\s*\))'
                db_match = re.search(db_tables_pattern, main_body)
                if db_match:
                    replacement = f"""# Initialize system and create tables
    initialize_system()
    
    # Create database tables
    with app.app_context():
        db.create_all()
"""
                    main_body = main_body.replace(db_match.group(1), replacement)
            else:
                # Just add initialize_system at the beginning
                main_body = f"""
    # Initialize system
    initialize_system()
    
    # Create database tables
    with app.app_context():
        db.create_all()
{main_body.lstrip()}"
        
        # Reconstruct the main block
        fixed_main_block = f"{main_declaration}{main_body}\n    {app_run}"
        
        # Replace in content
        content = content.replace(main_match.group(0), fixed_main_block)
        
        # Save the file
        backup_file = f"{file_path}.backup"
        with open(backup_file, 'w', encoding='utf-8') as f:
            f.write(content)
        
        print(f"✅ Fixed! Backup saved as {backup_file}")
        
        # Now write the fixed content to app.py
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        
        print("✅ Fixed app.py successfully!")
        print("\n📋 Changes made:")
        print("1. Removed @app.before_first_request decorator")
        print("2. Added initialize_system() call in main block")
        print("3. Created backup of original file")
        
        return True
    else:
        print("❌ Could not find main block")
        return False

def quick_fix():
    """Quick fix for the specific error"""
    file_path = 'app.py'
    
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    # Find the problematic line
    for i, line in enumerate(lines):
        if '@app.before_first_request' in line:
            print(f"Found @app.before_first_request at line {i+1}")
            # Remove this line
            lines[i] = ''
            break
    
    # Find the main block and add initialize_system call
    in_main_block = False
    found_db_create = False
    for i, line in enumerate(lines):
        if 'if __name__ == \'__main__\':' in line:
            in_main_block = True
        elif in_main_block and 'db.create_all()' in line and not found_db_create:
            # Insert initialize_system() call before this line
            indent = len(line) - len(line.lstrip())
            spaces = ' ' * indent
            lines.insert(i, f"{spaces}# Initialize system\n{spaces}initialize_system()\n\n")
            found_db_create = True
            break
    
    # Write back
    backup_file = f"{file_path}.backup"
    with open(backup_file, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    print(f"✅ Created backup: {backup_file}")
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.writelines(lines)
    
    print("✅ Applied quick fix!")
    return True

def manual_fix_instructions():
    """Print manual fix instructions"""
    print("\n" + "="*60)
    print("MANUAL FIX INSTRUCTIONS")
    print("="*60)
    print("\nStep 1: Find this line in app.py:")
    print('   @app.before_first_request')
    print("   Remove it or comment it out.")
    
    print("\nStep 2: Find the main block (around line 3000):")
    print("   if __name__ == '__main__':")
    
    print("\nStep 3: Inside the main block, find:")
    print("   # Create database tables")
    print("   with app.app_context():")
    print("       db.create_all()")
    
    print("\nStep 4: Add this line BEFORE the db.create_all() block:")
    print("   # Initialize system")
    print("   initialize_system()")
    
    print("\nThe final section should look like:")
    print("""
if __name__ == '__main__':
    # Initialize system
    initialize_system()
    
    # Create database tables
    with app.app_context():
        db.create_all()
    
    print("=" * 60)
    # ... rest of your code ...
    """)

def main():
    print("="*60)
    print("Flask before_first_request Fix Tool")
    print("="*60)
    
    if not os.path.exists('app.py'):
        print("❌ Error: app.py not found in current directory!")
        sys.exit(1)
    
    print("\nChoose fix method:")
    print("1. Automatic fix (recommended)")
    print("2. Quick fix")
    print("3. Show manual instructions")
    print("4. Exit")
    
    choice = input("\nEnter choice (1-4): ").strip()
    
    if choice == '1':
        if fix_app_py():
            print("\n✅ Fix applied successfully!")
            print("You can now run: python3 app.py")
        else:
            print("\n❌ Fix failed. Try manual method.")
            manual_fix_instructions()
    elif choice == '2':
        if quick_fix():
            print("\n✅ Quick fix applied!")
            print("You can now run: python3 app.py")
    elif choice == '3':
        manual_fix_instructions()
    elif choice == '4':
        print("Exiting...")
    else:
        print("❌ Invalid choice")

if __name__ == '__main__':
    main()
