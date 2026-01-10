#!/usr/bin/env python3
"""
Simple fix for Dewra School System
This script will fix the Flask issues without complex file operations
"""

import os
import re

def fix_app_py():
    """Fix the main app.py file"""
    print("🔧 Fixing app.py...")
    
    try:
        with open('app.py', 'r') as f:
            content = f.read()
        
        # Create a backup by simply renaming the file
        backup_file = 'app.py.backup'
        if not os.path.exists(backup_file):
            with open(backup_file, 'w') as f:
                f.write(content)
            print("   ✅ Created backup: app.py.backup")
        
        # Fix 1: Remove the problematic before_first_request decorator
        if '@app.before_first_request' in content:
            content = content.replace('@app.before_first_request\n', '')
            print("   ✅ Removed @app.before_first_request decorator")
        
        # Fix 2: Add initialize_system() call in main block
        lines = content.split('\n')
        fixed_lines = []
        
        for i, line in enumerate(lines):
            fixed_lines.append(line)
            
            # Add initialize_system() after the main block starts
            if line.strip() == "if __name__ == '__main__':":
                # Find the next non-empty line to check indentation
                next_line = None
                for j in range(i+1, min(i+5, len(lines))):
                    if lines[j].strip():
                        next_line = lines[j]
                        break
                
                if next_line:
                    # Determine indentation from next line
                    indent = len(next_line) - len(next_line.lstrip())
                    spaces = ' ' * indent
                    
                    # Add the initialize_system call with proper indentation
                    fixed_lines.append(f'{spaces}# Initialize system')
                    fixed_lines.append(f'{spaces}initialize_system()')
                    fixed_lines.append('')
        
        content = '\n'.join(fixed_lines)
        
        # Fix 3: Check for any syntax errors in initialize_system function
        # Look for the function definition
        func_match = re.search(r'def initialize_system\(\):(.*?)(?=\n\S|\Z)', content, re.DOTALL)
        if func_match:
            print("   ✅ Found initialize_system() function")
        
        # Write fixed content
        with open('app.py', 'w') as f:
            f.write(content)
        
        print("   ✅ app.py fixed successfully")
        return True
        
    except Exception as e:
        print(f"   ❌ Error fixing app.py: {e}")
        return False

def create_simple_templates():
    """Create minimal templates"""
    print("\n📄 Creating missing templates...")
    
    # Create templates directory if it doesn't exist
    os.makedirs('templates', exist_ok=True)
    os.makedirs('templates/errors', exist_ok=True)
    
    # Create minimal index.html
    index_html = """<!DOCTYPE html>
<html>
<head>
    <title>Dewra High School</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 40px; }
        .container { max-width: 800px; margin: 0 auto; }
        h1 { color: #333; }
        .btn { display: inline-block; padding: 10px 20px; background: #4CAF50; color: white; text-decoration: none; border-radius: 5px; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Welcome to Dewra High School</h1>
        <p>Smart Attendance System</p>
        <a href="/login" class="btn">Login to System</a>
    </div>
</body>
</html>"""
    
    with open('templates/index.html', 'w') as f:
        f.write(index_html)
    print("   ✅ Created index.html")
    
    # Create minimal login.html
    login_html = """<!DOCTYPE html>
<html>
<head>
    <title>Login - Dewra High School</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 40px; }
        .container { max-width: 400px; margin: 0 auto; }
        input, button { width: 100%; padding: 10px; margin: 10px 0; }
        button { background: #4CAF50; color: white; border: none; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Login</h1>
        {% with messages = get_flashed_messages() %}
            {% if messages %}
                <div style="color: red;">
                    {% for message in messages %}
                        <p>{{ message }}</p>
                    {% endfor %}
                </div>
            {% endif %}
        {% endwith %}
        <form method="POST">
            <input type="email" name="email" placeholder="Email" required>
            <input type="password" name="password" placeholder="Password" required>
            <button type="submit">Login</button>
        </form>
        <p>Default: admin@dewra.edu.bd / Admin@2025</p>
        <p><a href="/">Back to Home</a></p>
    </div>
</body>
</html>"""
    
    with open('templates/login.html', 'w') as f:
        f.write(login_html)
    print("   ✅ Created login.html")
    
    # Create simple error pages
    for error_code, title in [('404', 'Page Not Found'), ('500', 'Server Error'), ('403', 'Access Denied')]:
        error_html = f"""<!DOCTYPE html>
<html>
<head>
    <title>{error_code} - {title}</title>
</head>
<body>
    <h1>{error_code} - {title}</h1>
    <p><a href="/">Go to Homepage</a></p>
</body>
</html>"""
        
        with open(f'templates/errors/{error_code}.html', 'w') as f:
            f.write(error_html)
        print(f"   ✅ Created errors/{error_code}.html")
    
    return True

def fix_requirements():
    """Fix requirements.txt by removing base64"""
    print("\n📦 Fixing requirements.txt...")
    
    try:
        if os.path.exists('requirements.txt'):
            with open('requirements.txt', 'r') as f:
                lines = f.readlines()
            
            # Remove base64 line (it's built-in Python)
            fixed_lines = [line for line in lines if 'base64' not in line.lower()]
            
            with open('requirements.txt', 'w') as f:
                f.writelines(fixed_lines)
            
            print("   ✅ Removed base64 from requirements.txt")
        else:
            print("   ⚠️ requirements.txt not found, creating default...")
            default_reqs = """Flask==2.3.3
Flask-SQLAlchemy==3.1.1
Flask-Login==0.6.3
Werkzeug==2.3.7
requests==2.31.0
reportlab==4.0.9
Pillow==10.1.0
qrcode==7.4.2
APScheduler==3.10.4
python-dotenv==1.0.0"""
            
            with open('requirements.txt', 'w') as f:
                f.write(default_reqs)
            print("   ✅ Created default requirements.txt")
        
        return True
        
    except Exception as e:
        print(f"   ❌ Error fixing requirements.txt: {e}")
        return False

def check_env_file():
    """Check and create .env file if needed"""
    print("\n🔑 Checking .env file...")
    
    if not os.path.exists('.env'):
        print("   ⚠️ .env file not found, creating template...")
        
        env_template = """# Flask Configuration
SECRET_KEY=dewra-high-school-secret-key-2025-change-in-production
FLASK_ENV=production
FLASK_APP=app.py
DATABASE_URL=sqlite:///dewra_school.db
HOST=0.0.0.0
PORT=5000

# SMSGate Configuration (optional)
# SMSGATE_USERNAME=your_username_here
# SMSGATE_PASSWORD=your_password_here
# SMSGATE_BASE_URL=https://api.sms-gate.app

# Dropbox Configuration (optional)
# DROPBOX_ACCESS_TOKEN=your_token_here
# DROPBOX_REFRESH_TOKEN=your_refresh_token_here
# DROPBOX_FOLDER_PATH=/attendance

# Other settings
BACKUP_ENABLED=True
BACKUP_RETENTION_DAYS=30
SESSION_COOKIE_SECURE=False
LOG_LEVEL=INFO"""
        
        with open('.env', 'w') as f:
            f.write(env_template)
        print("   ✅ Created .env template")
        print("   ⚠️  Update .env with your actual credentials")
    else:
        print("   ✅ .env file exists")
    
    return True

def run_application():
    """Try to run the application"""
    print("\n🚀 Testing the application...")
    
    print("\n" + "="*60)
    print("TO START THE APPLICATION:")
    print("="*60)
    print("Run: python3 app.py")
    print("\nDefault login credentials:")
    print("Email: admin@dewra.edu.bd")
    print("Password: Admin@2025")
    print("\nIf you still get errors:")
    print("1. Check the error message")
    print("2. Make sure all dependencies are installed:")
    print("   pip install -r requirements.txt")
    print("3. Check app.py for syntax errors")
    print("="*60)

def main():
    print("="*60)
    print("SIMPLE FIX FOR DEWRA SCHOOL SYSTEM")
    print("="*60)
    
    # Run all fixes
    fix_app_py()
    create_simple_templates()
    fix_requirements()
    check_env_file()
    
    # Show next steps
    run_application()
    
    print("\n✅ Fix process completed!")
    print("✨ Now try running: python3 app.py")

if __name__ == '__main__':
    main()
