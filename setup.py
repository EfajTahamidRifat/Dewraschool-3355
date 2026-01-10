#!/usr/bin/env python3
"""
Dewra High School Attendance System - Setup Script
Run: python setup.py
"""

import os
import sys
import subprocess
import webbrowser
from datetime import datetime

def print_colored(text, color_code):
    """Print colored text"""
    colors = {
        'red': '\033[91m',
        'green': '\033[92m',
        'yellow': '\033[93m',
        'blue': '\033[94m',
        'magenta': '\033[95m',
        'cyan': '\033[96m',
        'white': '\033[97m',
        'reset': '\033[0m'
    }
    print(f"{colors.get(color_code, '')}{text}{colors['reset']}")

def print_banner():
    """Print system banner"""
    banner = """
╔══════════════════════════════════════════════════════════════════════════╗
║                                                                          ║
║  ██████╗ ███████╗ ██╗    ██╗ ██████╗  █████╗     ██╗  ██╗██╗ ██████╗██╗  ║
║  ██╔══██╗██╔════╝ ██║    ██║██╔══██╗██╔══██╗    ██║  ██║██║██╔════╝██║  ║
║  ██║  ██║█████╗   ██║ █╗ ██║██████╔╝███████║    ███████║██║██║     ██║  ║
║  ██║  ██║██╔══╝   ██║███╗██║██╔══██╗██╔══██║    ██╔══██║██║██║     ██║  ║
║  ██████╔╝███████╗ ╚███╔███╔╝██║  ██║██║  ██║    ██║  ██║██║╚██████╗██║  ║
║  ╚═════╝ ╚══════╝  ╚══╝╚══╝ ╚═╝  ╚═╝╚═╝  ╚═╝    ╚═╝  ╚═╝╚═╝ ╚═════╝╚═╝  ║
║                                                                          ║
║               Smart Attendance & SMS Notification System                 ║
║                         Dewra High School                                ║
║                        Established 1970                                  ║
║                                                                          ║
╚══════════════════════════════════════════════════════════════════════════╝
    """
    print_colored(banner, 'cyan')

def check_python_version():
    """Check Python version"""
    print_colored("🔍 Checking Python version...", "blue")
    if sys.version_info < (3, 8):
        print_colored("❌ Python 3.8 or higher is required", "red")
        sys.exit(1)
    print_colored(f"✅ Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro} detected", "green")

def create_virtual_environment():
    """Create virtual environment"""
    print_colored("🔧 Creating virtual environment...", "blue")
    if not os.path.exists('venv'):
        subprocess.run([sys.executable, '-m', 'venv', 'venv'], check=True)
        print_colored("✅ Virtual environment created", "green")
    else:
        print_colored("✅ Virtual environment already exists", "yellow")

def install_dependencies():
    """Install required packages"""
    print_colored("📦 Installing dependencies...", "blue")
    
    if os.name == 'nt':  # Windows
        pip_path = os.path.join('venv', 'Scripts', 'pip')
    else:  # Linux/Mac
        pip_path = os.path.join('venv', 'bin', 'pip')
    
    # Upgrade pip first
    subprocess.run([pip_path, 'install', '--upgrade', 'pip'], check=True)
    
    # Install requirements
    result = subprocess.run([pip_path, 'install', '-r', 'requirements.txt'], 
                          capture_output=True, text=True)
    
    if result.returncode == 0:
        print_colored("✅ Dependencies installed successfully", "green")
    else:
        print_colored("❌ Error installing dependencies:", "red")
        print(result.stderr)
        sys.exit(1)

def create_directories():
    """Create necessary directories"""
    print_colored("📁 Creating directories...", "blue")
    
    directories = [
        'static/uploads/teachers',
        'static/uploads/students',
        'static/uploads/signatures',
        'static/uploads/qrcodes',
        'static/uploads/pdfs',
        'static/css',
        'static/js',
        'static/fonts',
        'templates/teacher',
        'templates/admin',
        'templates/errors',
        'templates/partials',
        'instance/backups',
        'logs',
    ]
    
    for directory in directories:
        os.makedirs(directory, exist_ok=True)
        print_colored(f"  ✓ Created: {directory}", "green")
    
    print_colored("✅ All directories created", "green")

def create_env_file():
    """Create .env file if not exists"""
    print_colored("⚙️  Creating environment file...", "blue")
    
    env_file = '.env'
    if not os.path.exists(env_file):
        env_content = """# Dewra High School Attendance System - Environment Variables

# Flask Configuration
SECRET_KEY=dewra-high-school-secret-key-2025-change-this-in-production
FLASK_ENV=development
FLASK_APP=app.py
FLASK_DEBUG=True

# Database Configuration
DATABASE_URL=sqlite:///dewra_school.db

# Server Configuration
HOST=0.0.0.0
PORT=5000

# SMS Configuration (TextBee)
TEXTBEE_API_KEY=your_textbee_api_key_here
TEXTBEE_DEVICE_ID=your_device_id_here
TEXTBEE_SIGNING_SECRET=your_signing_secret_here

# Dropbox Configuration (Optional)
DROPBOX_ACCESS_TOKEN=your_dropbox_token_here
DROPBOX_REFRESH_TOKEN=your_dropbox_refresh_token_here
DROPBOX_FOLDER_PATH=/attendance

# Backup Configuration
BACKUP_ENABLED=True
BACKUP_RETENTION_DAYS=30

# Security
CSRF_SECRET_KEY=csrf-secret-dewra-2025
SESSION_COOKIE_SECURE=False

# Logging
LOG_LEVEL=INFO
LOG_FILE=logs/dewra_system.log
"""
        
        with open(env_file, 'w') as f:
            f.write(env_content)
        print_colored("✅ Created .env file with default values", "green")
    else:
        print_colored("✅ .env file already exists", "yellow")

def initialize_database():
    """Initialize database with default data"""
    print_colored("🗄️  Initializing database...", "blue")
    
    if os.name == 'nt':  # Windows
        python_path = os.path.join('venv', 'Scripts', 'python')
    else:  # Linux/Mac
        python_path = os.path.join('venv', 'bin', 'python')
    
    # Run database initialization
    result = subprocess.run([python_path, '-c', """
import sys
sys.path.insert(0, '.')

from app import app, db
from werkzeug.security import generate_password_hash
from datetime import datetime
import json

with app.app_context():
    # Create tables
    db.create_all()
    print("✅ Database tables created")
    
    # Check for super admin
    from app import User
    if not User.query.filter_by(role='super_admin').first():
        admin = User(
            username='admin',
            email='admin@dewra.edu.bd',
            password=generate_password_hash('Admin@2025'),
            role='super_admin',
            phone='+8801234567890',
            is_active=True
        )
        db.session.add(admin)
        print("✅ Super admin created")
        print("   📧 Email: admin@dewra.edu.bd")
        print("   🔑 Password: Admin@2025")
    
    # Check for default classes
    from app import Class
    if Class.query.count() == 0:
        classes_data = [
            {'name': '6', 'sections': ['A', 'B', 'C'], 'description': 'Class Six'},
            {'name': '7', 'sections': ['A', 'B', 'C'], 'description': 'Class Seven'},
            {'name': '8', 'sections': ['A', 'B', 'C'], 'description': 'Class Eight'},
            {'name': '9', 'sections': ['A', 'B'], 'description': 'Class Nine'},
            {'name': '10', 'sections': ['A', 'B'], 'description': 'Class Ten'},
        ]
        
        for class_data in classes_data:
            class_obj = Class(
                name=class_data['name'],
                sections=json.dumps(class_data['sections']),
                description=class_data['description']
            )
            db.session.add(class_obj)
        print("✅ Default classes created")
    
    # Check for default subjects
    from app import Subject
    if Subject.query.count() == 0:
        subjects = [
            {'name': 'Bangla', 'code': 'BAN', 'description': 'Bangla Language and Literature'},
            {'name': 'English', 'code': 'ENG', 'description': 'English Language and Literature'},
            {'name': 'Mathematics', 'code': 'MAT', 'description': 'Mathematics'},
            {'name': 'General Science', 'code': 'SCI', 'description': 'General Science'},
            {'name': 'Social Science', 'code': 'SOC', 'description': 'Social Science'},
            {'name': 'Religion', 'code': 'REL', 'description': 'Religion and Moral Education'},
            {'name': 'ICT', 'code': 'ICT', 'description': 'Information and Communication Technology'},
            {'name': 'Physical Education', 'code': 'PE', 'description': 'Physical Education and Health'},
        ]
        
        for subject_data in subjects:
            subject = Subject(
                name=subject_data['name'],
                code=subject_data['code'],
                description=subject_data['description']
            )
            db.session.add(subject)
        print("✅ Default subjects created")
    
    db.session.commit()
    print("🎉 Database initialization complete!")
"""], capture_output=True, text=True)
    
    print(result.stdout)
    if result.stderr:
        print_colored("⚠️  Warnings:", "yellow")
        print(result.stderr)

def create_sample_templates():
    """Create sample templates for testing"""
    print_colored("📝 Creating sample templates...", "blue")
    
    # Create a simple index.html if not exists
    index_html = """{% extends "base.html" %}

{% block content %}
<div class="hero-section">
    <h1>Dewra High School Attendance System</h1>
    <p>Smart attendance tracking with instant SMS notifications</p>
    <a href="{{ url_for('login') }}" class="btn btn-primary">Login</a>
</div>
{% endblock %}
"""
    
    templates_dir = 'templates'
    if not os.path.exists(os.path.join(templates_dir, 'index.html')):
        with open(os.path.join(templates_dir, 'index.html'), 'w') as f:
            f.write(index_html)
        print_colored("✅ Created sample index.html", "green")

def print_success_message():
    """Print success message"""
    print_colored("\n" + "="*60, "cyan")
    print_colored("✨ SETUP COMPLETE! ✨", "green")
    print_colored("="*60, "cyan")
    
    print_colored("\n📋 Next Steps:", "yellow")
    print_colored("1. Activate virtual environment:", "white")
    print_colored("   Windows: venv\\Scripts\\activate", "cyan")
    print_colored("   Linux/Mac: source venv/bin/activate", "cyan")
    
    print_colored("\n2. Run the application:", "white")
    print_colored("   python app.py", "cyan")
    
    print_colored("\n3. Open your browser and go to:", "white")
    print_colored("   http://localhost:5000", "cyan")
    
    print_colored("\n4. Login credentials:", "white")
    print_colored("   📧 Email: admin@dewra.edu.bd", "green")
    print_colored("   🔑 Password: Admin@2025", "green")
    
    print_colored("\n5. Configure SMS and Dropbox in admin panel", "white")
    
    print_colored("\n" + "="*60, "cyan")
    print_colored("\n🌟 Remember the motto:", "magenta")
    print_colored("প্রত্যেকটা ছাত্র-ছাত্রী বাবা-মার কাছে সন্তান,", "white")
    print_colored("শিক্ষকের কাছে আদর্শবান একজন ছাত্র,", "white")
    print_colored("আর আমার কাছে তোমরা নিউক্লিয়ার শক্তি—", "white")
    print_colored("চাইলে বদলে দিতে পারো সমাজ, রাষ্ট্র, পুরো পৃথিবী।", "white")
    print_colored("— সাইফুল হাওলাদার", "yellow")
    print_colored("="*60, "cyan")

def main():
    """Main setup function"""
    print_banner()
    
    print_colored("\n🚀 Starting Dewra High School System Setup...", "cyan")
    print_colored("="*60, "cyan")
    
    try:
        # Step 1: Check Python
        check_python_version()
        
        # Step 2: Create venv
        create_virtual_environment()
        
        # Step 3: Install dependencies
        install_dependencies()
        
        # Step 4: Create directories
        create_directories()
        
        # Step 5: Create .env file
        create_env_file()
        
        # Step 6: Initialize database
        initialize_database()
        
        # Step 7: Create sample templates
        create_sample_templates()
        
        # Print success message
        print_success_message()
        
        # Ask to open browser
        response = input("\n🌐 Open browser now? (y/n): ").lower()
        if response == 'y':
            webbrowser.open('http://localhost:5000')
            
    except KeyboardInterrupt:
        print_colored("\n\n⚠️  Setup interrupted by user", "yellow")
        sys.exit(1)
    except Exception as e:
        print_colored(f"\n❌ Setup failed: {str(e)}", "red")
        sys.exit(1)

if __name__ == '__main__':
    main()
