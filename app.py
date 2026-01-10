import os
import json
import hashlib
import hmac
import base64
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from threading import Thread
import io
import requests
import secrets
from urllib.parse import urlparse

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file, abort, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import inch, cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image as PILImage
import qrcode

# Initialize Flask app
app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', secrets.token_hex(32))
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///dewra_school.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max upload
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True in production
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)

# Ensure upload directories exist
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'teachers'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'signatures'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'students'), exist_ok=True)

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please login to access this page.'
login_manager.login_message_category = 'warning'

# ============= SMSGate Configuration =============
SMSGATE_BASE_URL = os.getenv("SMSGATE_BASE_URL", "https://api.sms-gate.app")
SMSGATE_USERNAME = os.getenv("SMSGATE_USERNAME")
SMSGATE_PASSWORD = os.getenv("SMSGATE_PASSWORD")

TOKEN_CACHE = {
    "token": None,
    "expires_at": None
}

# ============= DATABASE MODELS =============
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='teacher')  # super_admin, teacher
    profile_image = db.Column(db.String(200))
    assigned_classes = db.Column(db.Text, default='{}')  # JSON: {"6": ["A", "B"], "7": ["A"]}
    assigned_subjects = db.Column(db.Text, default='{}')  # JSON: {"6": [1, 2], "7": [3]}
    phone = db.Column(db.String(20))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    def get_assigned_classes_dict(self):
        return json.loads(self.assigned_classes) if self.assigned_classes else {}
    
    def get_assigned_subjects_dict(self):
        return json.loads(self.assigned_subjects) if self.assigned_subjects else {}
    
    def is_assigned_to(self, class_name, section=None, subject_id=None):
        assigned_classes = self.get_assigned_classes_dict()
        assigned_subjects = self.get_assigned_subjects_dict()
        
        if class_name not in assigned_classes:
            return False
        
        if section and section not in assigned_classes[class_name]:
            return False
        
        if subject_id and str(subject_id) not in assigned_subjects.get(class_name, []):
            return False
            
        return True

class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    roll_number = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    father_name = db.Column(db.String(100))
    father_phone = db.Column(db.String(20), nullable=False)
    mother_name = db.Column(db.String(100))
    mother_phone = db.Column(db.String(20))
    class_name = db.Column(db.String(10), nullable=False)  # 6, 7, 8, 9, 10
    section = db.Column(db.String(5), nullable=False)  # A, B, C
    address = db.Column(db.Text)
    date_of_birth = db.Column(db.Date)
    photo = db.Column(db.String(200))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    __table_args__ = (
        db.UniqueConstraint('class_name', 'section', 'roll_number', name='unique_student_roll'),
    )

class Class(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(10), unique=True, nullable=False)  # 6, 7, 8, 9, 10
    sections = db.Column(db.Text, nullable=False)  # JSON: ["A", "B", "C"]
    description = db.Column(db.String(200))
    class_teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    
    class_teacher = db.relationship('User', foreign_keys=[class_teacher_id])

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class TeacherAssignment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    class_name = db.Column(db.String(10), nullable=False)
    section = db.Column(db.String(5), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    
    teacher = db.relationship('User', backref='assignments')
    subject = db.relationship('Subject', backref='assignments')
    
    __table_args__ = (
        db.UniqueConstraint('teacher_id', 'class_name', 'section', 'subject_id', name='unique_teacher_assignment'),
    )

class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'), nullable=False)
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    class_name = db.Column(db.String(10), nullable=False)
    section = db.Column(db.String(5), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    status = db.Column(db.String(10), nullable=False)  # present, absent, late
    date = db.Column(db.Date, nullable=False)
    day = db.Column(db.String(20), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    sms_status = db.Column(db.String(20), default='pending')  # pending, sent, failed
    pdf_path = db.Column(db.String(500))
    pdf_url = db.Column(db.String(500))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    
    student = db.relationship('Student', backref='attendances')
    teacher = db.relationship('User', backref='attendances')
    subject = db.relationship('Subject', backref='attendances')
    
    __table_args__ = (
        db.UniqueConstraint('student_id', 'date', 'subject_id', name='unique_daily_attendance'),
    )

class AttendanceSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    teacher_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    class_name = db.Column(db.String(10), nullable=False)
    section = db.Column(db.String(5), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subject.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    total_students = db.Column(db.Integer, default=0)
    present_count = db.Column(db.Integer, default=0)
    absent_count = db.Column(db.Integer, default=0)
    pdf_generated = db.Column(db.Boolean, default=False)
    pdf_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    
    teacher = db.relationship('User', backref='attendance_sessions')
    subject = db.relationship('Subject', backref='attendance_sessions')

class SMSLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    attendance_id = db.Column(db.Integer, db.ForeignKey('attendance.id'))
    phone = db.Column(db.String(20), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, sent, failed, delivered
    response = db.Column(db.Text)
    message_id = db.Column(db.String(100))
    retry_count = db.Column(db.Integer, default=0)
    sent_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    
    attendance = db.relationship('Attendance', backref='sms_logs')

class CustomMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    message_type = db.Column(db.String(20), nullable=False)  # present, absent, late, general
    message_text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class SMSConfig(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    api_key = db.Column(db.String(200))
    device_id = db.Column(db.String(100))
    signing_secret = db.Column(db.String(200))
    max_concurrent = db.Column(db.Integer, default=10)
    rate_limit_per_minute = db.Column(db.Integer, default=60)
    enabled = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class DropboxConfig(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    access_token = db.Column(db.String(200))
    refresh_token = db.Column(db.String(200))
    folder_path = db.Column(db.String(200), default='/attendance')
    enabled = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class SystemSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_name = db.Column(db.String(200), default='Dewra High School')
    school_logo = db.Column(db.String(500), default='https://i.supaimg.com/5838a1ce-b184-48bc-b370-5250b7e25a58.png')
    school_address = db.Column(db.Text, default='ভাংগা, ফরিদপুর')
    established_year = db.Column(db.Integer, default=1970)
    head_teacher_name = db.Column(db.String(100), default='Head Teacher')
    head_teacher_signature = db.Column(db.String(200))
    motto = db.Column(db.Text, default='প্রত্যেকটা ছাত্র-ছাত্রী বাবা-মার কাছে সন্তান, শিক্ষকের কাছে আদর্শবান একজন ছাত্র, আর আমার কাছে তোমরা নিউক্লিয়ার শক্তি— চাইলে বদলে দিতে পারো সমাজ, রাষ্ট্র, পুরো পৃথিবী। — সাইফুল হাওলাদার')
    theme_color = db.Column(db.String(20), default='#00d4ff')
    secondary_color = db.Column(db.String(20), default='#ff00ea')
    accent_color = db.Column(db.String(20), default='#00ff88')
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

class DailyQuote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    quote = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100))
    category = db.Column(db.String(50))  # motivation, education, success, teacher
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    action = db.Column(db.String(50), nullable=False)  # login, logout, create, update, delete
    module = db.Column(db.String(50))  # student, attendance, teacher, etc.
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    
    user = db.relationship('User', backref='activities')

class BackupLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    backup_type = db.Column(db.String(20))  # auto, manual
    file_path = db.Column(db.String(500))
    file_size = db.Column(db.Integer)
    status = db.Column(db.String(20))  # success, failed
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

# ============= HELPER FUNCTIONS =============
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

def log_activity(action, module=None, details=None):
    """Log user activity"""
    if current_user.is_authenticated:
        log = ActivityLog(
            user_id=current_user.id,
            action=action,
            module=module,
            details=details,
            ip_address=request.remote_addr if request else '127.0.0.1',
            user_agent=request.user_agent.string if request else 'System'
        )
        db.session.add(log)
        db.session.commit()

def teacher_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'teacher':
            flash('Access denied. Teacher only.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def super_admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'super_admin':
            flash('Access denied. Super Admin only.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def allowed_file(filename, allowed_extensions=None):
    if allowed_extensions is None:
        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'svg'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions

def get_today_quote():
    """Get random motivational quote"""
    quote = DailyQuote.query.filter_by(is_active=True).order_by(db.func.random()).first()
    return quote

def generate_qr_code(data, filename):
    """Generate QR code for attendance"""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(data)
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save to bytes
    img_byte_arr = io.BytesIO()
    img.save(img_byte_arr, format='PNG')
    img_byte_arr.seek(0)
    
    # Save to file
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'qrcodes', filename)
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, 'wb') as f:
        f.write(img_byte_arr.getvalue())
    
    return f'uploads/qrcodes/{filename}'

# ============= CONTEXT PROCESSORS =============
@app.context_processor
def inject_datetime():
    """Make datetime module available in all templates"""
    return dict(datetime=datetime, timezone=timezone)

@app.context_processor
def inject_system_settings():
    """Make system settings available in all templates"""
    settings = SystemSettings.query.first()
    if not settings:
        settings = SystemSettings()
        db.session.add(settings)
        db.session.commit()
    return dict(school_settings=settings)

@app.context_processor
def inject_current_year():
    """Inject current year for copyright"""
    return dict(current_year=datetime.now(timezone.utc).year)

@app.context_processor  
def inject_quote():
    """Inject motivational quote for all pages"""
    quote = get_today_quote()
    return dict(daily_quote=quote)

# ============= SMSGATE HELPER FUNCTIONS =============
def format_phone_e164(phone: str):
    """Format Bangladesh phone number to E.164 format"""
    if not phone:
        return None
    
    # Remove all non-digit characters
    phone = "".join(filter(str.isdigit, phone))
    
    # Handle various Bangladesh phone formats
    if phone.startswith("01") and len(phone) == 11:
        return f"+880{phone[1:]}"
    if phone.startswith("8801") and len(phone) == 13:
        return f"+{phone}"
    if phone.startswith("1") and len(phone) == 10:
        return f"+880{phone}"
    if phone.startswith("0"):
        return f"+880{phone[1:]}"
    if len(phone) >= 10:
        return f"+880{phone[-10:]}"
    
    return None

def get_jwt_token():
    """Get JWT token from SMSGate (cached)"""
    global TOKEN_CACHE
    
    # Check if token is still valid (with 5 minute buffer)
    if TOKEN_CACHE["token"] and TOKEN_CACHE["expires_at"]:
        if datetime.now(timezone.utc) < TOKEN_CACHE["expires_at"]:
            return TOKEN_CACHE["token"], None
    
    if not SMSGATE_USERNAME or not SMSGATE_PASSWORD:
        return None, "SMSGate credentials not configured in environment variables"
    
    # Create Basic Auth header
    auth_string = f"{SMSGATE_USERNAME}:{SMSGATE_PASSWORD}"
    auth_encoded = base64.b64encode(auth_string.encode()).decode()
    
    headers = {
        "Authorization": f"Basic {auth_encoded}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "scopes": ["messages:send", "messages:read"],
        "ttl": 3600  # 1 hour
    }
    
    try:
        response = requests.post(
            f"{SMSGATE_BASE_URL}/3rdparty/v1/auth/token",
            headers=headers,
            json=payload,
            timeout=20
        )
        
        if response.status_code in (200, 201):
            data = response.json()
            token = data.get("access_token")
            
            # Cache token (expire 5 minutes before actual expiry)
            TOKEN_CACHE["token"] = token
            TOKEN_CACHE["expires_at"] = datetime.now(timezone.utc) + timedelta(seconds=3500)
            
            return token, None
        
        return None, f"HTTP {response.status_code}: {response.text}"
        
    except Exception as e:
        return None, str(e)

def send_sms_via_smsgate(phone_numbers, message, retry=1):
    """Send SMS using SMSGate API"""
    
    token, error = get_jwt_token()
    if error:
        return {
            "success": False,
            "error": error,
            "results": []
        }
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    
    results = []
    
    for phone in phone_numbers:
        formatted_phone = format_phone_e164(phone)
        
        if not formatted_phone:
            results.append({
                "phone": phone,
                "success": False,
                "status": "Invalid",
                "error": "Invalid phone format"
            })
            continue
        
        payload = {
            "textMessage": {
                "text": message
            },
            "phoneNumbers": [formatted_phone]
        }
        
        try:
            response = requests.post(
                f"{SMSGATE_BASE_URL}/3rdparty/v1/messages",
                headers=headers,
                json=payload,
                timeout=30
            )
            
            # SMSGate returns 202 for accepted messages
            if response.status_code in (200, 201, 202):
                status = "Processing" if response.status_code == 202 else "Sent"
                
                results.append({
                    "phone": formatted_phone,
                    "success": True,
                    "status": status,
                    "provider_status_code": response.status_code,
                    "response": response.text
                })
            else:
                results.append({
                    "phone": formatted_phone,
                    "success": False,
                    "status": "Failed",
                    "provider_status_code": response.status_code,
                    "error": response.text
                })
                
        except requests.exceptions.RequestException as e:
            # Retry once if network error
            if retry > 0:
                time.sleep(2)
                return send_sms_via_smsgate(phone_numbers, message, retry=retry-1)
            
            results.append({
                "phone": formatted_phone,
                "success": False,
                "status": "NetworkError",
                "error": str(e)
            })
    
    return {
        "success": any(r["success"] for r in results),
        "results": results
    }

# ============= SMS HANDLER (SMSGATE VERSION) =============
def send_single_sms(phone, message, config=None):
    """Send single SMS via SMSGate"""
    try:
        result = send_sms_via_smsgate([phone], message)
        
        if result["results"]:
            sms_result = result["results"][0]
            
            # Get message ID from response if available
            message_id = None
            try:
                if sms_result.get("response"):
                    response_data = json.loads(sms_result["response"])
                    message_id = response_data.get("messageId") or response_data.get("id")
            except:
                pass
            
            return (
                sms_result["success"],
                sms_result.get("error", sms_result.get("status", "Unknown")),
                sms_result.get("response"),
                message_id
            )
        
        return False, "No result from SMSGate", None, None
            
    except Exception as e:
        return False, str(e), None, None

def send_sms_bulk(sms_tasks):
    """Send multiple SMS in parallel using SMSGate"""
    # Check if SMSGate is configured via environment variables
    if not SMSGATE_USERNAME or not SMSGATE_PASSWORD:
        return {'success': 0, 'failed': len(sms_tasks), 'error': 'SMSGate credentials not configured'}
    
    # Also check database config for rate limiting
    config = SMSConfig.query.first()
    
    results = {'success': 0, 'failed': 0, 'logs': []}
    
    # Rate limiting
    max_workers = config.max_concurrent if config else 10
    delay_between_batches = 60.0 / (config.rate_limit_per_minute if config and config.rate_limit_per_minute > 0 else 60)
    
    total_tasks = len(sms_tasks)
    batch_size = max_workers
    
    for i in range(0, total_tasks, batch_size):
        batch = sms_tasks[i:i + batch_size]
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_task = {
                executor.submit(send_single_sms, phone, message, None): (phone, message, att_id)
                for phone, message, att_id in batch
            }
            
            for future in as_completed(future_to_task):
                phone, message, att_id = future_to_task[future]
                try:
                    success, response_msg, response_data, message_id = future.result()
                    
                    # Create log
                    log = SMSLog(
                        attendance_id=att_id,
                        phone=phone,
                        message=message,
                        status='sent' if success else 'failed',
                        response=str(response_data) if response_data else response_msg,
                        message_id=message_id
                    )
                    db.session.add(log)
                    
                    # Update attendance status
                    if att_id:
                        attendance = Attendance.query.get(att_id)
                        if attendance:
                            attendance.sms_status = 'sent' if success else 'failed'
                    
                    if success:
                        results['success'] += 1
                    else:
                        results['failed'] += 1
                        
                    results['logs'].append({
                        'phone': phone,
                        'status': 'sent' if success else 'failed',
                        'message': response_msg[:100]
                    })
                    
                except Exception as e:
                    results['failed'] += 1
                    results['logs'].append({
                        'phone': phone,
                        'status': 'failed',
                        'message': str(e)[:100]
                    })
        
        db.session.commit()
        
        # Rate limiting delay between batches
        if i + batch_size < total_tasks and delay_between_batches > 0:
            time.sleep(delay_between_batches)
    
    return results

def get_sms_message(student, status, class_name, section, date=None):
    """Get SMS message template"""
    if date is None:
        date = datetime.now(timezone.utc).date()
    
    custom_msg = CustomMessage.query.filter_by(message_type=status).first()
    
    if custom_msg:
        msg = custom_msg.message_text
    else:
        if status == 'present':
            msg = "Dear Guardian, your child [Student Name], Roll [Roll], is present today in class [Class]. - Dewra High School"
        elif status == 'absent':
            msg = "Dear Guardian, your child [Student Name], Roll [Roll], is absent today in class [Class]. - Dewra High School"
        else:
            msg = "Dear Guardian, your child [Student Name], Roll [Roll], is [Status] today in class [Class]. - Dewra High School"
    
    # Replace placeholders
    msg = msg.replace('[Student Name]', student.name)\
             .replace('[Roll]', str(student.roll_number))\
             .replace('[Class]', f"{class_name}-{section}")\
             .replace('[Date]', date.strftime('%d/%m/%Y'))\
             .replace('[Day]', date.strftime('%A'))\
             .replace('[Status]', status.capitalize())
    
    return msg

# ============= PDF GENERATOR =============
def generate_attendance_pdf(attendance_session):
    """Generate beautiful PDF matching website theme"""
    
    # Get data
    subject = Subject.query.get(attendance_session.subject_id)
    teacher = User.query.get(attendance_session.teacher_id)
    school = SystemSettings.query.first()
    
    # Get attendance records for this session
    attendance_records = Attendance.query.filter_by(
        date=attendance_session.date,
        class_name=attendance_session.class_name,
        section=attendance_session.section,
        subject_id=attendance_session.subject_id,
        teacher_id=attendance_session.teacher_id
    ).order_by(Attendance.student_id).all()
    
    # Get all students in class
    students = Student.query.filter_by(
        class_name=attendance_session.class_name,
        section=attendance_session.section,
        is_active=True
    ).order_by(Student.roll_number).all()
    
    # Create attendance dictionary
    attendance_dict = {record.student_id: record.status for record in attendance_records}
    
    # Create PDF buffer
    buffer = io.BytesIO()
    
    # Custom styles
    styles = getSampleStyleSheet()
    
    # Title style
    title_style = ParagraphStyle(
        'Title',
        parent=styles['Heading1'],
        fontSize=28,
        textColor=colors.HexColor(school.theme_color if school else '#00d4ff'),
        alignment=TA_CENTER,
        spaceAfter=15,
        fontName='Helvetica-Bold',
        spaceBefore=20
    )
    
    # Subtitle style
    subtitle_style = ParagraphStyle(
        'Subtitle',
        parent=styles['Normal'],
        fontSize=16,
        textColor=colors.HexColor('#e0e6ff'),
        alignment=TA_CENTER,
        spaceAfter=25
    )
    
    # Info style
    info_style = ParagraphStyle(
        'Info',
        parent=styles['Normal'],
        fontSize=12,
        textColor=colors.HexColor('#8891b5'),
        alignment=TA_CENTER,
        spaceAfter=20
    )
    
    # Create document
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        topMargin=1*cm,
        bottomMargin=1*cm,
        leftMargin=1*cm,
        rightMargin=1*cm,
        title=f'Attendance - Class {attendance_session.class_name}{attendance_session.section}'
    )
    
    elements = []
    
    # Add school logo if available
    try:
        if school and school.school_logo:
            if school.school_logo.startswith('http'):
                logo_response = requests.get(school.school_logo, timeout=10)
                if logo_response.status_code == 200:
                    logo_img = Image(io.BytesIO(logo_response.content))
                else:
                    logo_img = None
            else:
                # Local file
                if os.path.exists(os.path.join('static', school.school_logo)):
                    logo_img = Image(os.path.join('static', school.school_logo))
                else:
                    logo_img = None
            
            if logo_img:
                logo_img.drawHeight = 1.2*inch
                logo_img.drawWidth = 1.2*inch
                logo_img.hAlign = 'CENTER'
                elements.append(logo_img)
                elements.append(Spacer(1, 0.2*inch))
    except:
        pass
    
    # School name
    elements.append(Paragraph(f"<b>{school.school_name if school else 'Dewra High School'}</b>", title_style))
    
    # Address and established year
    address_text = f"{school.school_address if school else 'ভাংগা, ফরিদপুর'} | Established {school.established_year if school else 1970}"
    elements.append(Paragraph(address_text, subtitle_style))
    
    # Attendance info
    info_text = f"""
    <b>Class:</b> {attendance_session.class_name}-{attendance_session.section} | 
    <b>Subject:</b> {subject.name if subject else 'N/A'} | 
    <b>Date:</b> {attendance_session.date.strftime('%A, %d %B %Y')} | 
    <b>Teacher:</b> {teacher.username if teacher else 'N/A'}
    """
    elements.append(Paragraph(info_text, info_style))
    
    # Summary statistics
    summary_text = f"""
    <b>Total Students:</b> {attendance_session.total_students} | 
    <b>Present:</b> {attendance_session.present_count} | 
    <b>Absent:</b> {attendance_session.absent_count} | 
    <b>Attendance Rate:</b> {(attendance_session.present_count/attendance_session.total_students*100 if attendance_session.total_students > 0 else 0):.1f}%
    """
    elements.append(Paragraph(summary_text, info_style))
    
    elements.append(Spacer(1, 0.3*inch))
    
    # Table data
    data = [['Roll No', 'Student Name', "Father's Phone", 'Status', 'Remarks']]
    
    for student in students:
        status = attendance_dict.get(student.id, 'absent')
        
        if status == 'present':
            status_display = '✅ Present'
            status_color = colors.HexColor('#00cc66')
        elif status == 'late':
            status_display = '⏰ Late'
            status_color = colors.HexColor('#ffaa00')
        else:
            status_display = '❌ Absent'
            status_color = colors.HexColor('#ff3366')
        
        # Get attendance record for remarks
        record = next((r for r in attendance_records if r.student_id == student.id), None)
        remarks = record.notes if record and record.notes else ''
        
        data.append([
            student.roll_number,
            student.name,
            student.father_phone,
            status_display,
            remarks[:30]  # Limit remarks length
        ])
    
    # Create table
    table = Table(data, colWidths=[0.8*inch, 2.5*inch, 1.5*inch, 1.2*inch, 1.5*inch])
    
    # Table style
    table_style = TableStyle([
        # Header
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor(school.theme_color if school else '#00d4ff')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,0), 11),
        ('BOTTOMPADDING', (0,0), (-1,0), 12),
        ('TOPPADDING', (0,0), (-1,0), 12),
        ('ALIGN', (0,0), (-1,0), 'CENTER'),
        ('GRID', (0,0), (-1,0), 0.5, colors.white),
        
        # Data rows
        ('FONTNAME', (0,1), (-1,-1), 'Helvetica'),
        ('FONTSIZE', (0,1), (-1,-1), 10),
        ('TOPPADDING', (0,1), (-1,-1), 8),
        ('BOTTOMPADDING', (0,1), (-1,-1), 8),
        ('ALIGN', (0,1), (0,-1), 'CENTER'),  # Roll No
        ('ALIGN', (2,1), (2,-1), 'CENTER'),  # Phone
        ('ALIGN', (3,1), (3,-1), 'CENTER'),  # Status
        ('ALIGN', (4,1), (4,-1), 'LEFT'),    # Remarks
        
        # Grid
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cccccc')),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor(school.theme_color if school else '#00d4ff')),
    ])
    
    # Alternating row colors and status colors
    for i in range(1, len(data)):
        # Alternating background
        if i % 2 == 0:
            table_style.add('BACKGROUND', (0,i), (-1,i), colors.HexColor('#f8f9fa'))
        else:
            table_style.add('BACKGROUND', (0,i), (-1,i), colors.white)
        
        # Status color based on attendance
        status = attendance_dict.get(students[i-1].id, 'absent')
        if status == 'present':
            table_style.add('TEXTCOLOR', (3,i), (3,i), colors.HexColor('#00cc66'))
            table_style.add('FONTNAME', (3,i), (3,i), 'Helvetica-Bold')
        elif status == 'late':
            table_style.add('TEXTCOLOR', (3,i), (3,i), colors.HexColor('#ffaa00'))
            table_style.add('FONTNAME', (3,i), (3,i), 'Helvetica-Bold')
        else:
            table_style.add('TEXTCOLOR', (3,i), (3,i), colors.HexColor('#ff3366'))
            table_style.add('FONTNAME', (3,i), (3,i), 'Helvetica-Bold')
    
    table.setStyle(table_style)
    elements.append(table)
    
    elements.append(Spacer(1, 0.5*inch))
    
    # Signatures section
    signatures_data = [
        ['Class Teacher Signature', 'Head Teacher Signature'],
        ['__________________________', '__________________________'],
        [f"{teacher.username if teacher else 'Class Teacher'}", 
         f"{school.head_teacher_name if school and school.head_teacher_name else 'Head Teacher'}"],
        [f"Date: {attendance_session.date.strftime('%d/%m/%Y')}", 
         f"Date: {attendance_session.date.strftime('%d/%m/%Y')}"]
    ]
    
    signatures_table = Table(signatures_data, colWidths=[3.5*inch, 3.5*inch])
    signatures_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,0), 12),
        ('TEXTCOLOR', (0,0), (-1,0), colors.HexColor(school.theme_color if school else '#00d4ff')),
        ('TOPPADDING', (0,0), (-1,-1), 12),
        ('BOTTOMPADDING', (0,0), (-1,-1), 12),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    
    elements.append(signatures_table)
    
    # Footer
    elements.append(Spacer(1, 0.3*inch))
    
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors.HexColor('#6c757d'),
        alignment=TA_CENTER,
        spaceAfter=5
    )
    
    elements.append(Paragraph(
        "Generated by Dewra High School Smart Attendance System | Featured by Saiful Hawlader",
        footer_style
    ))
    elements.append(Paragraph(
        "স্মার্ট অ্যাটেন্ডেন্স সিস্টেম | শিক্ষার জন্য প্রযুক্তি, প্রযুক্তির জন্য শিক্ষা",
        footer_style
    ))
    
    # QR Code with session info
    try:
        session_info = {
            'school': school.school_name if school else 'Dewra High School',
            'class': f"{attendance_session.class_name}-{attendance_session.section}",
            'subject': subject.name if subject else 'N/A',
            'date': attendance_session.date.strftime('%Y-%m-%d'),
            'teacher': teacher.username if teacher else 'N/A',
            'total': attendance_session.total_students,
            'present': attendance_session.present_count,
            'absent': attendance_session.absent_count
        }
        
        qr_data = json.dumps(session_info, ensure_ascii=False)
        qr_filename = f"qr_{attendance_session.class_name}_{attendance_session.section}_{attendance_session.date}.png"
        qr_path = generate_qr_code(qr_data, qr_filename)
        
        # Add QR code to PDF
        qr_img = Image(os.path.join('static', qr_path))
        qr_img.drawHeight = 1*inch
        qr_img.drawWidth = 1*inch
        qr_img.hAlign = 'CENTER'
        elements.append(Spacer(1, 0.2*inch))
        elements.append(qr_img)
        
        elements.append(Paragraph(
            "Scan QR code for digital verification",
            footer_style
        ))
    except:
        pass
    
    # Build PDF
    doc.build(elements)
    buffer.seek(0)
    
    # Upload to Dropbox if configured
    dropbox_config = DropboxConfig.query.first()
    pdf_url = None
    
    if dropbox_config and dropbox_config.enabled and dropbox_config.access_token:
        pdf_url = upload_to_dropbox(buffer, f"attendance_{attendance_session.class_name}_{attendance_session.section}_{attendance_session.date}.pdf")
    
    return buffer, pdf_url

def upload_to_dropbox(pdf_buffer, filename):
    """Upload PDF to Dropbox"""
    try:
        dropbox_config = DropboxConfig.query.first()
        if not dropbox_config or not dropbox_config.enabled or not dropbox_config.access_token:
            return None
        
        headers = {
            'Authorization': f'Bearer {dropbox_config.access_token}',
            'Content-Type': 'application/octet-stream',
            'Dropbox-API-Arg': json.dumps({
                'path': f"{dropbox_config.folder_path}/{filename}",
                'mode': 'overwrite',
                'autorename': True,
                'mute': False
            })
        }
        
        response = requests.post(
            'https://content.dropboxapi.com/2/files/upload',
            headers=headers,
            data=pdf_buffer.getvalue(),
            timeout=30
        )
        
        if response.status_code == 200:
            # Create shared link
            share_headers = {
                'Authorization': f'Bearer {dropbox_config.access_token}',
                'Content-Type': 'application/json'
            }
            
            share_data = {
                'path': f"{dropbox_config.folder_path}/{filename}",
                'settings': {
                    'requested_visibility': 'public',
                    'audience': 'public',
                    'access': 'viewer'
                }
            }
            
            share_response = requests.post(
                'https://api.dropboxapi.com/2/sharing/create_shared_link_with_settings',
                headers=share_headers,
                json=share_data
            )
            
            if share_response.status_code == 200:
                return share_response.json().get('url')
            elif share_response.status_code == 409:  # Link already exists
                # Get existing link
                list_headers = {
                    'Authorization': f'Bearer {dropbox_config.access_token}',
                    'Content-Type': 'application/json'
                }
                
                list_data = {
                    'path': f"{dropbox_config.folder_path}/{filename}"
                }
                
                list_response = requests.post(
                    'https://api.dropboxapi.com/2/sharing/list_shared_links',
                    headers=list_headers,
                    json=list_data
                )
                
                if list_response.status_code == 200:
                    links = list_response.json().get('links', [])
                    if links:
                        return links[0].get('url')
            
    except Exception as e:
        app.logger.error(f"Dropbox upload error: {str(e)}")
    
    return None

# ============= ROUTES =============
@app.route('/')
def index():
    """Homepage with motivational quote"""
    quote = get_today_quote()
    
    # Add joyfull elements
    joy_messages = [
        "🎉 Welcome to Dewra High School Smart System!",
        "🌟 Education is the passport to the future!",
        "💡 Every student is a star waiting to shine!",
        "🚀 Let's make learning fun and effective!",
        "🌈 Together we can build a better tomorrow!"
    ]
    
    import random
    joy_message = random.choice(joy_messages)
    
    return render_template('index.html', 
                         quote=quote,
                         joy_message=joy_message)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        
        user = User.query.filter(
            db.func.lower(User.email) == email,
            User.is_active == True
        ).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            log_activity('login', 'auth', f"User {user.email} logged in")
            
            # Get random quote for teacher
            if user.role == 'teacher':
                quote = get_today_quote()
                if quote:
                    flash(f'✨ "{quote.quote}" - {quote.author}', 'info')
                else:
                    flash('🌟 Welcome back! Ready to inspire minds today?', 'success')
            else:
                flash('🔧 Admin dashboard loaded successfully!', 'success')
            
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('❌ Invalid email or password', 'danger')
            log_activity('failed_login', 'auth', f"Failed login attempt for {email}")
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    log_activity('logout', 'auth', f"User {current_user.email} logged out")
    logout_user()
    flash('👋 You have been logged out successfully.', 'info')
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    """Main dashboard based on role"""
    today = datetime.now(timezone.utc).date()
    
    if current_user.role == 'super_admin':
        # Admin dashboard
        stats = {
            'total_students': Student.query.filter_by(is_active=True).count(),
            'total_teachers': User.query.filter_by(role='teacher', is_active=True).count(),
            'today_attendance': Attendance.query.filter_by(date=today).count(),
            'pending_sms': SMSLog.query.filter_by(status='pending').count(),
            'active_classes': Class.query.count(),
            'total_subjects': Subject.query.count(),
        }
        
        # Recent activities
        recent_activities = ActivityLog.query.order_by(
            ActivityLog.created_at.desc()
        ).limit(15).all()
        
        # Today's attendance summary
        today_summary = db.session.query(
            db.func.count(Attendance.id).label('total'),
            db.func.sum(db.case((Attendance.status == 'present', 1), else_=0)).label('present'),
            db.func.sum(db.case((Attendance.status == 'absent', 1), else_=0)).label('absent')
        ).filter(Attendance.date == today).first()
        
        return render_template('admin/dashboard.html', 
                             stats=stats, 
                             recent_activities=recent_activities,
                             today_summary=today_summary)
    
    else:
        # Teacher dashboard
        assigned_classes = current_user.get_assigned_classes_dict()
        
        # Today's attendance stats
        today_attendance = Attendance.query.filter_by(
            teacher_id=current_user.id,
            date=today
        ).count()
        
        # This week's attendance
        week_start = today - timedelta(days=today.weekday())
        week_attendance = Attendance.query.filter(
            Attendance.teacher_id == current_user.id,
            Attendance.date >= week_start,
            Attendance.date <= today
        ).count()
        
        # Get recent attendance sessions
        recent_sessions = AttendanceSession.query.filter_by(
            teacher_id=current_user.id
        ).order_by(AttendanceSession.date.desc()).limit(10).all()
        
        # Get motivational quote
        quote = get_today_quote()
        
        # Teacher's classes with quick stats
        classes_with_stats = []
        for class_name, sections in assigned_classes.items():
            for section in sections:
                total_students = Student.query.filter_by(
                    class_name=class_name,
                    section=section,
                    is_active=True
                ).count()
                
                today_present = Attendance.query.filter_by(
                    teacher_id=current_user.id,
                    class_name=class_name,
                    section=section,
                    date=today,
                    status='present'
                ).count()
                
                classes_with_stats.append({
                    'class': class_name,
                    'section': section,
                    'total': total_students,
                    'present': today_present,
                    'absent': total_students - today_present if total_students > 0 else 0
                })
        
        return render_template('teacher/dashboard.html',
                             assigned_classes=assigned_classes,
                             today_attendance=today_attendance,
                             week_attendance=week_attendance,
                             recent_sessions=recent_sessions,
                             classes_with_stats=classes_with_stats,
                             quote=quote)

# ============= TEACHER ROUTES =============
@app.route('/attendance/take', methods=['GET', 'POST'])
@login_required
@teacher_required
def take_attendance():
    """Take attendance for assigned classes and subjects"""
    
    if request.method == 'POST':
        data = request.get_json()
        class_name = data.get('class_name')
        section = data.get('section')
        subject_id = data.get('subject_id')
        attendance_data = data.get('attendance', [])
        date_str = data.get('date', datetime.now(timezone.utc).date().isoformat())
        
        # Validate teacher assignment
        if not current_user.is_assigned_to(class_name, section, subject_id):
            return jsonify({'success': False, 'error': 'You are not assigned to this class/subject'}), 403
        
        try:
            attendance_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except:
            attendance_date = datetime.now(timezone.utc).date()
        
        # Check if attendance already taken for this session
        existing_session = AttendanceSession.query.filter_by(
            teacher_id=current_user.id,
            class_name=class_name,
            section=section,
            subject_id=subject_id,
            date=attendance_date
        ).first()
        
        if existing_session and existing_session.pdf_generated:
            return jsonify({
                'success': False, 
                'error': 'Attendance already taken for this session',
                'pdf_url': existing_session.pdf_url
            }), 400
        
        # Get subject
        subject = Subject.query.get(subject_id)
        if not subject:
            return jsonify({'success': False, 'error': 'Invalid subject'}), 400
        
        # Get all students in class
        students = Student.query.filter_by(
            class_name=class_name,
            section=section,
            is_active=True
        ).order_by(Student.roll_number).all()
        
        sms_tasks = []
        present_count = 0
        absent_count = 0
        
        # Process attendance
        for student in students:
            # Find attendance status for this student
            student_attendance = next((item for item in attendance_data if str(item['student_id']) == str(student.id)), None)
            status = student_attendance['status'] if student_attendance else 'absent'
            notes = student_attendance.get('notes', '') if student_attendance else ''
            
            # Update counts
            if status == 'present':
                present_count += 1
            else:
                absent_count += 1
            
            # Check if attendance already exists
            existing = Attendance.query.filter_by(
                student_id=student.id,
                teacher_id=current_user.id,
                date=attendance_date,
                subject_id=subject_id
            ).first()
            
            if existing:
                existing.status = status
                existing.notes = notes
                existing.sms_status = 'pending'  # Reset for new SMS
            else:
                attendance = Attendance(
                    student_id=student.id,
                    teacher_id=current_user.id,
                    class_name=class_name,
                    section=section,
                    subject_id=subject_id,
                    status=status,
                    date=attendance_date,
                    day=attendance_date.strftime('%A'),
                    year=attendance_date.year,
                    sms_status='pending',
                    notes=notes
                )
                db.session.add(attendance)
                db.session.flush()  # Get ID
                
                # Prepare SMS for absent students (optional: can be configured)
                if status == 'absent' and student.father_phone:
                    message = get_sms_message(student, status, class_name, section, attendance_date)
                    sms_tasks.append((student.father_phone, message, attendance.id))
        
        # Create or update attendance session
        if existing_session:
            existing_session.total_students = len(students)
            existing_session.present_count = present_count
            existing_session.absent_count = absent_count
            attendance_session = existing_session
        else:
            attendance_session = AttendanceSession(
                teacher_id=current_user.id,
                class_name=class_name,
                section=section,
                subject_id=subject_id,
                date=attendance_date,
                total_students=len(students),
                present_count=present_count,
                absent_count=absent_count,
                pdf_generated=False
            )
            db.session.add(attendance_session)
        
        db.session.commit()
        
        log_activity('take_attendance', 'attendance', 
                    f"Marked attendance for {class_name}-{section}, {subject.name}, {len(students)} students")
        
        # Generate PDF
        try:
            pdf_buffer, pdf_url = generate_attendance_pdf(attendance_session)
            
            # Update session with PDF info
            attendance_session.pdf_generated = True
            attendance_session.pdf_url = pdf_url
            
            # Save PDF locally
            pdf_filename = f"attendance_{class_name}_{section}_{attendance_date.strftime('%Y%m%d')}.pdf"
            pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'pdfs', pdf_filename)
            os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
            
            with open(pdf_path, 'wb') as f:
                f.write(pdf_buffer.getvalue())
            
            # Update attendance records with PDF path
            for attendance in Attendance.query.filter_by(
                teacher_id=current_user.id,
                class_name=class_name,
                section=section,
                subject_id=subject_id,
                date=attendance_date
            ):
                attendance.pdf_path = pdf_path
                attendance.pdf_url = pdf_url
            
            db.session.commit()
            
        except Exception as e:
            app.logger.error(f"PDF generation error: {str(e)}")
            pdf_url = None
        
        # Send SMS in background thread
        if sms_tasks:
            Thread(target=send_sms_bulk, args=(sms_tasks,)).start()
            flash('📱 SMS notifications are being sent to parents', 'info')
        
        return jsonify({
            'success': True,
            'message': f'✅ Attendance saved for {len(students)} students',
            'stats': {
                'total': len(students),
                'present': present_count,
                'absent': absent_count,
                'rate': f"{(present_count/len(students)*100 if len(students) > 0 else 0):.1f}%"
            },
            'pdf_url': pdf_url,
            'pdf_download_url': url_for('download_attendance_pdf', 
                                      class_name=class_name, 
                                      section=section,
                                      date=attendance_date.strftime('%Y-%m-%d'),
                                      subject_id=subject_id) if pdf_url else None
        })
    
    # GET request - show form
    assigned_classes = current_user.get_assigned_classes_dict()
    
    # Get subjects for each class
    class_subjects = {}
    for class_name in assigned_classes:
        subject_ids = current_user.get_assigned_subjects_dict().get(class_name, [])
        if subject_ids:
            subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all()
            class_subjects[class_name] = subjects
    
    # Get today's date
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    
    # Get motivational message
    messages = [
        "🌟 Make every student feel special today!",
        "💫 Your attention builds their confidence!",
        "🎯 Today's attendance shapes tomorrow's leaders!",
        "🌈 Every mark matters in a student's journey!",
        "🚀 Let's make today's class unforgettable!"
    ]
    import random
    motivational_msg = random.choice(messages)
    
    return render_template('teacher/take_attendance.html',
                         assigned_classes=assigned_classes,
                         class_subjects=class_subjects,
                         today=today,
                         motivational_msg=motivational_msg)

@app.route('/attendance/history')
@login_required
@teacher_required
def attendance_history():
    """View attendance history"""
    
    page = request.args.get('page', 1, type=int)
    class_filter = request.args.get('class', 'all')
    date_filter = request.args.get('date', '')
    subject_filter = request.args.get('subject', 'all')
    
    query = AttendanceSession.query.filter_by(teacher_id=current_user.id)
    
    if class_filter != 'all':
        query = query.filter_by(class_name=class_filter)
    
    if subject_filter != 'all':
        query = query.filter_by(subject_id=subject_filter)
    
    if date_filter:
        try:
            filter_date = datetime.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter_by(date=filter_date)
        except:
            pass
    
    # Order by date descending
    attendance_history = query.order_by(AttendanceSession.date.desc())\
                             .paginate(page=page, per_page=15, error_out=False)
    
    assigned_classes = current_user.get_assigned_classes_dict()
    
    # Get all subjects teacher is assigned to
    all_subjects = []
    for class_name in assigned_classes:
        subject_ids = current_user.get_assigned_subjects_dict().get(class_name, [])
        if subject_ids:
            subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all()
            all_subjects.extend(subjects)
    
    # Remove duplicates
    all_subjects = list({subject.id: subject for subject in all_subjects}.values())
    
    return render_template('teacher/attendance_history.html',
                         attendance_history=attendance_history,
                         assigned_classes=assigned_classes,
                         all_subjects=all_subjects,
                         class_filter=class_filter,
                         date_filter=date_filter,
                         subject_filter=subject_filter)

@app.route('/attendance/download/<class_name>/<section>/<date>/<subject_id>')
@login_required
def download_attendance_pdf(class_name, section, date, subject_id):
    """Download PDF for specific attendance"""
    
    try:
        attendance_date = datetime.strptime(date, '%Y-%m-%d').date()
    except:
        flash('Invalid date format', 'danger')
        return redirect(url_for('attendance_history'))
    
    # Find attendance session
    attendance_session = AttendanceSession.query.filter_by(
        class_name=class_name,
        section=section,
        date=attendance_date,
        subject_id=subject_id
    ).first()
    
    if not attendance_session:
        flash('Attendance record not found', 'danger')
        return redirect(url_for('attendance_history'))
    
    # Check permission
    if current_user.role == 'teacher' and attendance_session.teacher_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('dashboard'))
    
    # Generate PDF if not already generated
    if not attendance_session.pdf_generated or not attendance_session.pdf_url:
        try:
            pdf_buffer, pdf_url = generate_attendance_pdf(attendance_session)
            attendance_session.pdf_generated = True
            attendance_session.pdf_url = pdf_url
            db.session.commit()
        except Exception as e:
            flash(f'Error generating PDF: {str(e)}', 'danger')
            return redirect(url_for('attendance_history'))
    
    # If PDF is stored locally
    if attendance_session.pdf_url and attendance_session.pdf_url.startswith('/'):
        return send_from_directory(
            os.path.dirname(attendance_session.pdf_url.replace('/static/', 'static/')),
            os.path.basename(attendance_session.pdf_url),
            as_attachment=True,
            download_name=f'attendance_{class_name}_{section}_{date}.pdf'
        )
    
    # If PDF is in Dropbox, redirect to URL
    elif attendance_session.pdf_url and attendance_session.pdf_url.startswith('http'):
        return redirect(attendance_session.pdf_url)
    
    else:
        # Generate on the fly
        try:
            pdf_buffer, _ = generate_attendance_pdf(attendance_session)
            return send_file(
                pdf_buffer,
                as_attachment=True,
                download_name=f'attendance_{class_name}_{section}_{date}.pdf',
                mimetype='application/pdf'
            )
        except Exception as e:
            flash(f'Error generating PDF: {str(e)}', 'danger')
            return redirect(url_for('attendance_history'))

@app.route('/students/my-classes')
@login_required
@teacher_required
def my_students():
    """View students in assigned classes"""
    
    assigned_classes = current_user.get_assigned_classes_dict()
    
    class_name = request.args.get('class', '')
    section = request.args.get('section', '')
    
    students = []
    selected_class = None
    selected_section = None
    
    if class_name and section and class_name in assigned_classes and section in assigned_classes[class_name]:
        students = Student.query.filter_by(
            class_name=class_name,
            section=section,
            is_active=True
        ).order_by(Student.roll_number).all()
        selected_class = class_name
        selected_section = section
    
    return render_template('teacher/my_students.html',
                         assigned_classes=assigned_classes,
                         students=students,
                         selected_class=selected_class,
                         selected_section=selected_section)

@app.route('/student/<int:student_id>')
@login_required
@teacher_required
def view_student(student_id):
    """View individual student profile and attendance history"""
    
    student = Student.query.get_or_404(student_id)
    
    # Check if teacher is assigned to this student's class
    if not current_user.is_assigned_to(student.class_name, student.section):
        flash('Access denied. You are not assigned to this class.', 'danger')
        return redirect(url_for('my_students'))
    
    # Get attendance history for this student (only for subjects teacher teaches)
    assigned_subjects = current_user.get_assigned_subjects_dict().get(student.class_name, [])
    
    if assigned_subjects:
        attendance_history = Attendance.query.filter(
            Attendance.student_id == student.id,
            Attendance.subject_id.in_(assigned_subjects),
            Attendance.teacher_id == current_user.id
        ).order_by(Attendance.date.desc()).limit(50).all()
    else:
        attendance_history = []
    
    # Calculate statistics
    total_classes = len(attendance_history)
    present_count = sum(1 for a in attendance_history if a.status == 'present')
    absent_count = sum(1 for a in attendance_history if a.status == 'absent')
    late_count = sum(1 for a in attendance_history if a.status == 'late')
    
    attendance_percentage = (present_count / total_classes * 100) if total_classes > 0 else 0
    
    # Get subject-wise attendance
    subject_stats = {}
    for attendance in attendance_history:
        subject_name = attendance.subject.name if attendance.subject else 'Unknown'
        if subject_name not in subject_stats:
            subject_stats[subject_name] = {'total': 0, 'present': 0}
        subject_stats[subject_name]['total'] += 1
        if attendance.status == 'present':
            subject_stats[subject_name]['present'] += 1
    
    return render_template('teacher/view_student.html',
                         student=student,
                         attendance_history=attendance_history,
                         total_classes=total_classes,
                         present_count=present_count,
                         absent_count=absent_count,
                         late_count=late_count,
                         attendance_percentage=attendance_percentage,
                         subject_stats=subject_stats)

@app.route('/teacher/profile', methods=['GET', 'POST'])
@login_required
@teacher_required
def teacher_profile():
    """Teacher profile management"""
    
    if request.method == 'POST':
        # Update profile info
        current_user.username = request.form.get('username', current_user.username)
        current_user.phone = request.form.get('phone', current_user.phone)
        
        # Handle profile image upload
        if 'profile_image' in request.files:
            file = request.files['profile_image']
            if file and file.filename != '' and allowed_file(file.filename):
                try:
                    # Process image
                    img = PILImage.open(file)
                    img.thumbnail((500, 500))
                    
                    # Save image
                    filename = secure_filename(f"teacher_{current_user.id}_{int(datetime.now(timezone.utc).timestamp())}.jpg")
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'teachers', filename)
                    img.save(filepath, 'JPEG', quality=85)
                    
                    # Update database
                    current_user.profile_image = f'uploads/teachers/{filename}'
                    
                except Exception as e:
                    flash(f'Error processing image: {str(e)}', 'danger')
        
        # Change password if provided
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')
        
        if current_password and new_password and confirm_password:
            if not check_password_hash(current_user.password, current_password):
                flash('Current password is incorrect', 'danger')
            elif new_password != confirm_password:
                flash('New passwords do not match', 'danger')
            elif len(new_password) < 6:
                flash('Password must be at least 6 characters long', 'danger')
            else:
                current_user.password = generate_password_hash(new_password)
                flash('Password changed successfully', 'success')
        
        db.session.commit()
        flash('Profile updated successfully', 'success')
        log_activity('update_profile', 'profile', 'Updated teacher profile')
        
        return redirect(url_for('teacher_profile'))
    
    # Get assigned classes with details
    assigned_classes = current_user.get_assigned_classes_dict()
    class_details = []
    
    for class_name, sections in assigned_classes.items():
        for section in sections:
            # Get subject names
            subject_ids = current_user.get_assigned_subjects_dict().get(class_name, [])
            subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all()
            subject_names = [s.name for s in subjects]
            
            # Get student count
            student_count = Student.query.filter_by(
                class_name=class_name,
                section=section,
                is_active=True
            ).count()
            
            class_details.append({
                'name': f"{class_name}-{section}",
                'subjects': subject_names,
                'students': student_count
            })
    
    return render_template('teacher/profile.html',
                         class_details=class_details)

# ============= SUPER ADMIN ROUTES =============
@app.route('/admin/teachers', methods=['GET', 'POST'])
@login_required
@super_admin_required
def manage_teachers():
    """Manage teachers - add, edit, deactivate"""
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            # Add new teacher
            username = request.form.get('username', '').strip()
            email = request.form.get('email', '').strip().lower()
            phone = request.form.get('phone', '').strip()
            password = request.form.get('password', '')
            
            # Validation
            if not username or not email or not password:
                flash('All fields are required', 'danger')
            elif User.query.filter_by(email=email).first():
                flash('Email already exists', 'danger')
            elif len(password) < 6:
                flash('Password must be at least 6 characters long', 'danger')
            else:
                teacher = User(
                    username=username,
                    email=email,
                    phone=phone,
                    password=generate_password_hash(password),
                    role='teacher',
                    is_active=True
                )
                db.session.add(teacher)
                db.session.commit()
                
                # Handle profile image upload
                if 'profile_image' in request.files:
                    file = request.files['profile_image']
                    if file and file.filename != '' and allowed_file(file.filename):
                        try:
                            img = PILImage.open(file)
                            img.thumbnail((500, 500))
                            
                            filename = secure_filename(f"teacher_{teacher.id}_{int(datetime.now(timezone.utc).timestamp())}.jpg")
                            filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'teachers', filename)
                            img.save(filepath, 'JPEG', quality=85)
                            
                            teacher.profile_image = f'uploads/teachers/{filename}'
                            db.session.commit()
                            
                        except Exception as e:
                            flash(f'Image upload error: {str(e)}', 'warning')
                
                flash(f'Teacher {username} added successfully', 'success')
                log_activity('add_teacher', 'teachers', f"Added teacher: {email}")
        
        elif action == 'edit':
            # Update teacher
            teacher_id = request.form.get('teacher_id')
            teacher = User.query.get(teacher_id)
            
            if teacher:
                teacher.username = request.form.get('username', teacher.username)
                teacher.email = request.form.get('email', teacher.email).lower()
                teacher.phone = request.form.get('phone', teacher.phone)
                
                # Handle profile image upload
                if 'profile_image' in request.files:
                    file = request.files['profile_image']
                    if file and file.filename != '' and allowed_file(file.filename):
                        try:
                            img = PILImage.open(file)
                            img.thumbnail((500, 500))
                            
                            filename = secure_filename(f"teacher_{teacher.id}_{int(datetime.now(timezone.utc).timestamp())}.jpg")
                            filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'teachers', filename)
                            img.save(filepath, 'JPEG', quality=85)
                            
                            teacher.profile_image = f'uploads/teachers/{filename}'
                            
                        except Exception as e:
                            flash(f'Image upload error: {str(e)}', 'warning')
                
                # Change password if provided
                new_password = request.form.get('new_password')
                if new_password:
                    if len(new_password) >= 6:
                        teacher.password = generate_password_hash(new_password)
                    else:
                        flash('Password must be at least 6 characters', 'warning')
                
                db.session.commit()
                flash('Teacher updated successfully', 'success')
                log_activity('update_teacher', 'teachers', f"Updated teacher: {teacher.email}")
        
        elif action == 'toggle_status':
            # Activate/Deactivate teacher
            teacher_id = request.form.get('teacher_id')
            teacher = User.query.get(teacher_id)
            if teacher:
                teacher.is_active = not teacher.is_active
                db.session.commit()
                status = "activated" if teacher.is_active else "deactivated"
                flash(f'Teacher {status}', 'warning' if teacher.is_active else 'danger')
                log_activity('toggle_teacher', 'teachers', f"{status} teacher: {teacher.email}")
        
        elif action == 'assign':
            # Assign classes and subjects to teacher
            teacher_id = request.form.get('teacher_id')
            teacher = User.query.get(teacher_id)
            
            if teacher:
                assigned_classes = {}
                assigned_subjects = {}
                
                # Get all class assignments
                for key in request.form:
                    if key.startswith('class_'):
                        parts = key.split('_')
                        if len(parts) >= 3:
                            class_name = parts[1]
                            section = parts[2]
                            
                            if class_name not in assigned_classes:
                                assigned_classes[class_name] = []
                            if section not in assigned_classes[class_name]:
                                assigned_classes[class_name].append(section)
                
                # Get all subject assignments
                for key in request.form:
                    if key.startswith('subject_'):
                        parts = key.split('_')
                        if len(parts) >= 3:
                            class_name = parts[1]
                            subject_id = parts[2]
                            
                            if class_name not in assigned_subjects:
                                assigned_subjects[class_name] = []
                            if subject_id not in assigned_subjects[class_name]:
                                assigned_subjects[class_name].append(subject_id)
                
                teacher.assigned_classes = json.dumps(assigned_classes)
                teacher.assigned_subjects = json.dumps(assigned_subjects)
                db.session.commit()
                
                flash(f'Classes and subjects assigned to {teacher.username}', 'success')
                log_activity('assign_teacher', 'teachers', f"Assigned classes to {teacher.username}")
        
        return redirect(url_for('manage_teachers'))
    
    # GET request - show teachers
    teachers = User.query.filter_by(role='teacher').order_by(
        db.case((User.is_active == True, 0), else_=1),
        User.created_at.desc()
    ).all()
    
    # Get all classes and subjects for assignment form
    classes = Class.query.all()
    subjects = Subject.query.all()
    
    return render_template('admin/manage_teachers.html', 
                         teachers=teachers,
                         classes=classes,
                         subjects=subjects)

@app.route('/admin/assign-teacher/<int:teacher_id>')
@login_required
@super_admin_required
def assign_teacher_form(teacher_id):
    """Form to assign classes and subjects to teacher"""
    
    teacher = User.query.get_or_404(teacher_id)
    classes = Class.query.all()
    subjects = Subject.query.all()
    
    # Parse current assignments
    assigned_classes = json.loads(teacher.assigned_classes) if teacher.assigned_classes else {}
    assigned_subjects = json.loads(teacher.assigned_subjects) if teacher.assigned_subjects else {}
    
    return render_template('admin/assign_teacher.html',
                         teacher=teacher,
                         classes=classes,
                         subjects=subjects,
                         assigned_classes=assigned_classes,
                         assigned_subjects=assigned_subjects)

@app.route('/admin/students', methods=['GET', 'POST'])
@login_required
@super_admin_required
def manage_students():
    """Manage students - add, edit, deactivate"""
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            # Add new student
            roll_number = request.form.get('roll_number', '').strip()
            name = request.form.get('name', '').strip()
            father_name = request.form.get('father_name', '').strip()
            father_phone = request.form.get('father_phone', '').strip()
            mother_name = request.form.get('mother_name', '').strip()
            mother_phone = request.form.get('mother_phone', '').strip()
            class_name = request.form.get('class_name', '').strip()
            section = request.form.get('section', '').strip().upper()
            address = request.form.get('address', '').strip()
            dob = request.form.get('date_of_birth', '')
            
            # Validation
            if not roll_number or not name or not father_phone or not class_name or not section:
                flash('Required fields are missing', 'danger')
            else:
                student = Student(
                    roll_number=roll_number,
                    name=name,
                    father_name=father_name,
                    father_phone=father_phone,
                    mother_name=mother_name,
                    mother_phone=mother_phone,
                    class_name=class_name,
                    section=section,
                    address=address,
                    is_active=True
                )
                
                # Parse date of birth
                if dob:
                    try:
                        student.date_of_birth = datetime.strptime(dob, '%Y-%m-%d').date()
                    except:
                        pass
                
                db.session.add(student)
                db.session.commit()
                
                # Handle student photo upload
                if 'photo' in request.files:
                    file = request.files['photo']
                    if file and file.filename != '' and allowed_file(file.filename):
                        try:
                            img = PILImage.open(file)
                            img.thumbnail((300, 300))
                            
                            filename = secure_filename(f"student_{student.id}_{int(datetime.now(timezone.utc).timestamp())}.jpg")
                            filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'students', filename)
                            img.save(filepath, 'JPEG', quality=85)
                            
                            student.photo = f'uploads/students/{filename}'
                            db.session.commit()
                            
                        except Exception as e:
                            flash(f'Image upload error: {str(e)}', 'warning')
                
                flash(f'Student {name} added successfully', 'success')
                log_activity('add_student', 'students', f"Added student: {name}")
        
        elif action == 'edit':
            # Update student
            student_id = request.form.get('student_id')
            student = Student.query.get(student_id)
            
            if student:
                student.roll_number = request.form.get('roll_number', student.roll_number)
                student.name = request.form.get('name', student.name)
                student.father_name = request.form.get('father_name', student.father_name)
                student.father_phone = request.form.get('father_phone', student.father_phone)
                student.mother_name = request.form.get('mother_name', student.mother_name)
                student.mother_phone = request.form.get('mother_phone', student.mother_phone)
                student.class_name = request.form.get('class_name', student.class_name)
                student.section = request.form.get('section', student.section).upper()
                student.address = request.form.get('address', student.address)
                
                # Parse date of birth
                dob = request.form.get('date_of_birth')
                if dob:
                    try:
                        student.date_of_birth = datetime.strptime(dob, '%Y-%m-%d').date()
                    except:
                        pass
                
                # Handle photo upload
                if 'photo' in request.files:
                    file = request.files['photo']
                    if file and file.filename != '' and allowed_file(file.filename):
                        try:
                            img = PILImage.open(file)
                            img.thumbnail((300, 300))
                            
                            filename = secure_filename(f"student_{student.id}_{int(datetime.now(timezone.utc).timestamp())}.jpg")
                            filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'students', filename)
                            img.save(filepath, 'JPEG', quality=85)
                            
                            student.photo = f'uploads/students/{filename}'
                            
                        except Exception as e:
                            flash(f'Image upload error: {str(e)}', 'warning')
                
                db.session.commit()
                flash('Student updated successfully', 'success')
                log_activity('update_student', 'students', f"Updated student: {student.name}")
        
        elif action == 'toggle_status':
            # Activate/Deactivate student
            student_id = request.form.get('student_id')
            student = Student.query.get(student_id)
            if student:
                student.is_active = not student.is_active
                db.session.commit()
                status = "activated" if student.is_active else "deactivated"
                flash(f'Student {status}', 'warning' if student.is_active else 'danger')
                log_activity('toggle_student', 'students', f"{status} student: {student.name}")
        
        elif action == 'bulk_import':
            # Handle bulk import from CSV
            if 'csv_file' in request.files:
                file = request.files['csv_file']
                if file and file.filename != '' and file.filename.endswith('.csv'):
                    try:
                        import csv
                        from io import TextIOWrapper
                        
                        csv_file = TextIOWrapper(file, encoding='utf-8')
                        reader = csv.DictReader(csv_file)
                        
                        imported = 0
                        errors = []
                        
                        for row in reader:
                            try:
                                # Validate required fields
                                required = ['roll_number', 'name', 'father_phone', 'class_name', 'section']
                                if not all(row.get(field) for field in required):
                                    errors.append(f"Missing fields in row: {row}")
                                    continue
                                
                                student = Student(
                                    roll_number=row['roll_number'].strip(),
                                    name=row['name'].strip(),
                                    father_name=row.get('father_name', '').strip(),
                                    father_phone=row['father_phone'].strip(),
                                    mother_name=row.get('mother_name', '').strip(),
                                    mother_phone=row.get('mother_phone', '').strip(),
                                    class_name=row['class_name'].strip(),
                                    section=row['section'].strip().upper(),
                                    address=row.get('address', '').strip(),
                                    is_active=True
                                )
                                
                                db.session.add(student)
                                imported += 1
                                
                                # Commit every 50 records
                                if imported % 50 == 0:
                                    db.session.commit()
                                    
                            except Exception as e:
                                errors.append(f"Error in row {row}: {str(e)}")
                        
                        db.session.commit()
                        
                        if errors:
                            flash(f'Imported {imported} students with {len(errors)} errors', 'warning')
                            app.logger.error(f"CSV import errors: {errors}")
                        else:
                            flash(f'Successfully imported {imported} students', 'success')
                        
                        log_activity('bulk_import', 'students', f"Imported {imported} students")
                        
                    except Exception as e:
                        flash(f'Error processing CSV file: {str(e)}', 'danger')
                else:
                    flash('Please upload a valid CSV file', 'danger')
        
        return redirect(url_for('manage_students'))
    
    # GET request - filter students
    class_filter = request.args.get('class', 'all')
    section_filter = request.args.get('section', 'all')
    status_filter = request.args.get('status', 'active')
    
    query = Student.query
    
    if class_filter != 'all':
        query = query.filter_by(class_name=class_filter)
    
    if section_filter != 'all':
        query = query.filter_by(section=section_filter)
    
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)
    
    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 20
    
    students = query.order_by(
        Student.class_name, 
        Student.section, 
        Student.roll_number
    ).paginate(page=page, per_page=per_page, error_out=False)
    
    # Get all classes for filter
    classes = Class.query.order_by(Class.name).all()
    
    # Get sections for selected class
    sections = []
    if class_filter != 'all':
        class_obj = Class.query.filter_by(name=class_filter).first()
        if class_obj:
            sections = json.loads(class_obj.sections)
    
    return render_template('admin/manage_students.html',
                         students=students,
                         classes=classes,
                         sections=sections,
                         class_filter=class_filter,
                         section_filter=section_filter,
                         status_filter=status_filter)

@app.route('/admin/classes', methods=['GET', 'POST'])
@login_required
@super_admin_required
def manage_classes():
    """Manage classes and sections"""
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            # Add new class
            name = request.form.get('name', '').strip()
            sections_input = request.form.get('sections', '').strip()
            description = request.form.get('description', '').strip()
            class_teacher_id = request.form.get('class_teacher_id')
            
            if not name:
                flash('Class name is required', 'danger')
            elif Class.query.filter_by(name=name).first():
                flash('Class already exists', 'danger')
            else:
                # Parse sections (comma separated or list)
                sections = []
                if sections_input:
                    if ',' in sections_input:
                        sections = [s.strip().upper() for s in sections_input.split(',')]
                    else:
                        sections = [sections_input.strip().upper()]
                else:
                    # Default sections based on class
                    if name in ['6', '7', '8']:
                        sections = ['A', 'B', 'C']
                    else:  # 9, 10
                        sections = ['A', 'B']
                
                class_obj = Class(
                    name=name,
                    sections=json.dumps(sections),
                    description=description,
                    class_teacher_id=class_teacher_id if class_teacher_id else None
                )
                db.session.add(class_obj)
                db.session.commit()
                
                flash(f'Class {name} added successfully', 'success')
                log_activity('add_class', 'classes', f"Added class: {name}")
        
        elif action == 'edit':
            # Update class
            class_id = request.form.get('class_id')
            class_obj = Class.query.get(class_id)
            
            if class_obj:
                sections_input = request.form.get('sections', '').strip()
                if sections_input:
                    if ',' in sections_input:
                        sections = [s.strip().upper() for s in sections_input.split(',')]
                    else:
                        sections = [sections_input.strip().upper()]
                    class_obj.sections = json.dumps(sections)
                
                class_obj.description = request.form.get('description', class_obj.description)
                class_obj.class_teacher_id = request.form.get('class_teacher_id') or None
                
                db.session.commit()
                flash('Class updated successfully', 'success')
                log_activity('update_class', 'classes', f"Updated class: {class_obj.name}")
        
        elif action == 'delete':
            # Delete class (only if no students)
            class_id = request.form.get('class_id')
            class_obj = Class.query.get(class_id)
            
            if class_obj:
                # Check if class has students
                student_count = Student.query.filter_by(class_name=class_obj.name, is_active=True).count()
                if student_count > 0:
                    flash(f'Cannot delete class {class_obj.name}. It has {student_count} students.', 'danger')
                else:
                    db.session.delete(class_obj)
                    db.session.commit()
                    flash(f'Class {class_obj.name} deleted', 'warning')
                    log_activity('delete_class', 'classes', f"Deleted class: {class_obj.name}")
        
        return redirect(url_for('manage_classes'))
    
    classes = Class.query.all()
    teachers = User.query.filter_by(role='teacher', is_active=True).all()
    
    return render_template('admin/manage_classes.html', 
                         classes=classes,
                         teachers=teachers)

@app.route('/admin/subjects', methods=['GET', 'POST'])
@login_required
@super_admin_required
def manage_subjects():
    """Manage subjects"""
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            # Add new subject
            name = request.form.get('name', '').strip()
            code = request.form.get('code', '').strip().upper()
            description = request.form.get('description', '').strip()
            
            if not name or not code:
                flash('Name and code are required', 'danger')
            elif Subject.query.filter_by(code=code).first():
                flash('Subject code already exists', 'danger')
            else:
                subject = Subject(
                    name=name,
                    code=code,
                    description=description
                )
                db.session.add(subject)
                db.session.commit()
                
                flash(f'Subject {name} added successfully', 'success')
                log_activity('add_subject', 'subjects', f"Added subject: {name}")
        
        elif action == 'edit':
            # Update subject
            subject_id = request.form.get('subject_id')
            subject = Subject.query.get(subject_id)
            
            if subject:
                subject.name = request.form.get('name', subject.name)
                code = request.form.get('code', subject.code).strip().upper()
                
                # Check if code is unique (except for this subject)
                existing = Subject.query.filter_by(code=code).first()
                if existing and existing.id != subject.id:
                    flash('Subject code already exists', 'danger')
                else:
                    subject.code = code
                    subject.description = request.form.get('description', subject.description)
                    db.session.commit()
                    flash('Subject updated successfully', 'success')
                    log_activity('update_subject', 'subjects', f"Updated subject: {subject.name}")
        
        elif action == 'delete':
            # Delete subject (only if not used)
            subject_id = request.form.get('subject_id')
            subject = Subject.query.get(subject_id)
            
            if subject:
                # Check if subject is used in attendance
                attendance_count = Attendance.query.filter_by(subject_id=subject.id).count()
                assignment_count = TeacherAssignment.query.filter_by(subject_id=subject.id).count()
                
                if attendance_count > 0 or assignment_count > 0:
                    flash(f'Cannot delete subject {subject.name}. It is used in {attendance_count} attendance records.', 'danger')
                else:
                    db.session.delete(subject)
                    db.session.commit()
                    flash(f'Subject {subject.name} deleted', 'warning')
                    log_activity('delete_subject', 'subjects', f"Deleted subject: {subject.name}")
        
        return redirect(url_for('manage_subjects'))
    
    subjects = Subject.query.order_by(Subject.name).all()
    return render_template('admin/manage_subjects.html', subjects=subjects)

@app.route('/admin/sms-config', methods=['GET', 'POST'])
@login_required
@super_admin_required
def sms_config():
    """Configure SMS settings"""
    
    config = SMSConfig.query.first()
    if not config:
        config = SMSConfig()
        db.session.add(config)
        db.session.commit()
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update':
            config.api_key = request.form.get('api_key', '').strip()
            config.device_id = request.form.get('device_id', '').strip()
            config.signing_secret = request.form.get('signing_secret', '').strip()
            
            try:
                config.max_concurrent = int(request.form.get('max_concurrent', 10))
                config.rate_limit_per_minute = int(request.form.get('rate_limit_per_minute', 60))
            except:
                config.max_concurrent = 10
                config.rate_limit_per_minute = 60
            
            config.enabled = 'enabled' in request.form
            config.updated_at = datetime.now(timezone.utc)
            
            db.session.commit()
            flash('SMS configuration updated', 'success')
            log_activity('update_sms_config', 'settings', 'Updated SMS configuration')
        
        elif action == 'test':
            # Test SMS configuration using SMSGate
            test_phone = request.form.get('test_phone', '').strip()
            test_message = request.form.get('test_message', 'Test SMS from Dewra High School Attendance System').strip()
            
            if not test_phone:
                flash('Phone number is required', 'danger')
            else:
                try:
                    success, message, response, msg_id = send_single_sms(test_phone, test_message)
                    
                    if success:
                        flash(f'✅ Test SMS sent successfully to {test_phone}', 'success')
                        log_activity('test_sms', 'settings', f"Test SMS sent to {test_phone}")
                    else:
                        flash(f'❌ SMS failed: {message}', 'danger')
                        log_activity('test_sms_failed', 'settings', f"Test SMS failed: {message}")
                        
                except Exception as e:
                    flash(f'❌ Error: {str(e)}', 'danger')
                    log_activity('test_sms_error', 'settings', f"Test SMS error: {str(e)}")
        
        return redirect(url_for('sms_config'))
    
    # Get SMS statistics
    sms_stats = {
        'total': SMSLog.query.count(),
        'sent': SMSLog.query.filter_by(status='sent').count(),
        'failed': SMSLog.query.filter_by(status='failed').count(),
        'pending': SMSLog.query.filter_by(status='pending').count(),
    }
    
    # Recent SMS logs
    recent_logs = SMSLog.query.order_by(SMSLog.sent_at.desc()).limit(10).all()
    
    # SMSGate status
    smsgate_status = "✅ Configured" if SMSGATE_USERNAME and SMSGATE_PASSWORD else "❌ Not configured"
    
    return render_template('admin/sms_config.html', 
                         config=config,
                         sms_stats=sms_stats,
                         recent_logs=recent_logs,
                         smsgate_status=smsgate_status)

@app.route('/admin/dropbox-config', methods=['GET', 'POST'])
@login_required
@super_admin_required
def dropbox_config():
    """Configure Dropbox settings"""
    
    config = DropboxConfig.query.first()
    if not config:
        config = DropboxConfig()
        db.session.add(config)
        db.session.commit()
    
    if request.method == 'POST':
        config.access_token = request.form.get('access_token', '').strip()
        config.refresh_token = request.form.get('refresh_token', '').strip()
        config.folder_path = request.form.get('folder_path', '/attendance').strip()
        config.enabled = 'enabled' in request.form
        config.updated_at = datetime.now(timezone.utc)
        
        db.session.commit()
        flash('Dropbox configuration updated', 'success')
        log_activity('update_dropbox_config', 'settings', 'Updated Dropbox configuration')
        
        return redirect(url_for('dropbox_config'))
    
    # Get Dropbox statistics
    pdf_stats = {
        'total': AttendanceSession.query.filter(AttendanceSession.pdf_generated == True).count(),
        'with_url': AttendanceSession.query.filter(AttendanceSession.pdf_url.isnot(None)).count(),
    }
    
    # Recent PDFs
    recent_pdfs = AttendanceSession.query.filter(
        AttendanceSession.pdf_generated == True
    ).order_by(AttendanceSession.created_at.desc()).limit(10).all()
    
    return render_template('admin/dropbox_config.html', 
                         config=config,
                         pdf_stats=pdf_stats,
                         recent_pdfs=recent_pdfs)

@app.route('/admin/custom-messages', methods=['GET', 'POST'])
@login_required
@super_admin_required
def custom_messages():
    """Manage custom SMS messages"""
    
    if request.method == 'POST':
        message_type = request.form.get('message_type')
        message_text = request.form.get('message_text', '').strip()
        
        if not message_type or not message_text:
            flash('Message type and text are required', 'danger')
        else:
            message = CustomMessage.query.filter_by(message_type=message_type).first()
            if message:
                message.message_text = message_text
                message.updated_at = datetime.now(timezone.utc)
            else:
                message = CustomMessage(message_type=message_type, message_text=message_text)
                db.session.add(message)
            
            db.session.commit()
            flash(f'{message_type.capitalize()} message template updated', 'success')
            log_activity('update_message', 'settings', f"Updated {message_type} message template")
        
        return redirect(url_for('custom_messages'))
    
    messages = CustomMessage.query.all()
    
    # Default messages if none exist
    default_messages = {
        'present': "Dear Guardian, your child [Student Name], Roll [Roll], is present today in class [Class]. - Dewra High School",
        'absent': "Dear Guardian, your child [Student Name], Roll [Roll], is absent today in class [Class]. - Dewra High School",
        'late': "Dear Guardian, your child [Student Name], Roll [Roll], is late today in class [Class]. - Dewra High School",
        'general': "Dear Guardian, this is a message from Dewra High School regarding your child [Student Name]."
    }
    
    # Create default messages if they don't exist
    for msg_type, msg_text in default_messages.items():
        if not CustomMessage.query.filter_by(message_type=msg_type).first():
            message = CustomMessage(message_type=msg_type, message_text=msg_text)
            db.session.add(message)
    
    db.session.commit()
    messages = CustomMessage.query.all()  # Refresh with defaults
    
    return render_template('admin/custom_messages.html', messages=messages)

@app.route('/admin/bulk-sms', methods=['GET', 'POST'])
@login_required
@super_admin_required
def bulk_sms():
    """Send bulk SMS to class"""
    
    if request.method == 'POST':
        class_name = request.form.get('class_name', '').strip()
        message = request.form.get('message', '').strip()
        send_to = request.form.get('send_to', 'father')  # father, mother, both
        
        if not class_name or not message:
            flash('Class and message are required', 'danger')
        else:
            # Get students
            students = Student.query.filter_by(
                class_name=class_name,
                is_active=True
            ).all()
            
            sms_tasks = []
            for student in students:
                # Prepare message with placeholders
                msg = message.replace('[Student Name]', student.name)\
                            .replace('[Roll]', student.roll_number)\
                            .replace('[Class]', f"{student.class_name}-{student.section}")
                
                # Add phone numbers based on selection
                if send_to in ['father', 'both'] and student.father_phone:
                    sms_tasks.append((student.father_phone, msg, None))
                
                if send_to in ['mother', 'both'] and student.mother_phone:
                    sms_tasks.append((student.mother_phone, msg, None))
            
            if sms_tasks:
                results = send_sms_bulk(sms_tasks)
                
                if results['success'] > 0:
                    flash(f'✅ {results["success"]} SMS sent successfully', 'success')
                if results['failed'] > 0:
                    flash(f'⚠️ {results["failed"]} SMS failed to send', 'warning')
                
                if results['success'] == 0 and results['failed'] == 0:
                    flash('No SMS sent - check SMS configuration', 'warning')
                
                log_activity('bulk_sms', 'sms', f"Sent bulk SMS to class {class_name}")
            else:
                flash('No valid phone numbers found for selected class', 'warning')
        
        return redirect(url_for('bulk_sms'))
    
    classes = Class.query.order_by(Class.name).all()
    return render_template('admin/bulk_sms.html', classes=classes)

@app.route('/admin/system-settings', methods=['GET', 'POST'])
@login_required
@super_admin_required
def system_settings():
    """System settings"""
    
    settings = SystemSettings.query.first()
    if not settings:
        settings = SystemSettings()
        db.session.add(settings)
        db.session.commit()
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update':
            settings.school_name = request.form.get('school_name', settings.school_name)
            settings.school_logo = request.form.get('school_logo', settings.school_logo)
            settings.school_address = request.form.get('school_address', settings.school_address)
            settings.head_teacher_name = request.form.get('head_teacher_name', settings.head_teacher_name)
            settings.motto = request.form.get('motto', settings.motto)
            
            try:
                settings.established_year = int(request.form.get('established_year', settings.established_year))
            except:
                settings.established_year = 1970
            
            # Handle signature upload
            if 'head_teacher_signature' in request.files:
                file = request.files['head_teacher_signature']
                if file and file.filename != '' and allowed_file(file.filename, {'png', 'jpg', 'jpeg'}):
                    try:
                        img = PILImage.open(file)
                        img.thumbnail((300, 100))
                        
                        filename = secure_filename(f"head_teacher_signature_{int(datetime.now(timezone.utc).timestamp())}.png")
                        filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'signatures', filename)
                        img.save(filepath, 'PNG')
                        
                        settings.head_teacher_signature = f'uploads/signatures/{filename}'
                        
                    except Exception as e:
                        flash(f'Error processing signature: {str(e)}', 'warning')
            
            # Theme colors
            settings.theme_color = request.form.get('theme_color', settings.theme_color)
            settings.secondary_color = request.form.get('secondary_color', settings.secondary_color)
            settings.accent_color = request.form.get('accent_color', settings.accent_color)
            
            settings.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            
            flash('System settings updated', 'success')
            log_activity('update_system_settings', 'settings', 'Updated system settings')
        
        elif action == 'backup':
            # Create manual backup
            try:
                backup_db()
                flash('Database backup created successfully', 'success')
                log_activity('manual_backup', 'settings', 'Created manual backup')
            except Exception as e:
                flash(f'Backup failed: {str(e)}', 'danger')
                log_activity('backup_failed', 'settings', f"Backup failed: {str(e)}")
        
        return redirect(url_for('system_settings'))
    
    # Get system statistics
    stats = {
        'total_students': Student.query.filter_by(is_active=True).count(),
        'total_teachers': User.query.filter_by(role='teacher', is_active=True).count(),
        'total_attendance': Attendance.query.count(),
        'database_size': get_database_size(),
        'last_backup': BackupLog.query.filter_by(status='success').order_by(BackupLog.created_at.desc()).first(),
    }
    
    # Get recent backups
    recent_backups = BackupLog.query.order_by(BackupLog.created_at.desc()).limit(5).all()
    
    return render_template('admin/system_settings.html',
                         stats=stats,
                         recent_backups=recent_backups)

@app.route('/admin/change-password', methods=['GET', 'POST'])
@login_required
@super_admin_required
def change_admin_password():
    """Change super admin password"""
    
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        if not current_password or not new_password or not confirm_password:
            flash('All password fields are required', 'danger')
        elif not check_password_hash(current_user.password, current_password):
            flash('Current password is incorrect', 'danger')
        elif new_password != confirm_password:
            flash('New passwords do not match', 'danger')
        elif len(new_password) < 8:
            flash('Password must be at least 8 characters long', 'danger')
        else:
            current_user.password = generate_password_hash(new_password)
            db.session.commit()
            flash('✅ Password changed successfully', 'success')
            log_activity('change_password', 'auth', 'Super admin changed password')
            return redirect(url_for('dashboard'))
    
    return render_template('admin/change_password.html')

@app.route('/admin/quotes', methods=['GET', 'POST'])
@login_required
@super_admin_required
def manage_quotes():
    """Manage motivational quotes"""
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'add':
            quote = request.form.get('quote', '').strip()
            author = request.form.get('author', '').strip()
            category = request.form.get('category', 'motivation')
            
            if not quote:
                flash('Quote text is required', 'danger')
            else:
                new_quote = DailyQuote(
                    quote=quote,
                    author=author,
                    category=category,
                    is_active=True
                )
                db.session.add(new_quote)
                db.session.commit()
                
                flash('Quote added successfully', 'success')
                log_activity('add_quote', 'quotes', 'Added new quote')
        
        elif action == 'edit':
            quote_id = request.form.get('quote_id')
            quote_obj = DailyQuote.query.get(quote_id)
            
            if quote_obj:
                quote_obj.quote = request.form.get('quote', quote_obj.quote)
                quote_obj.author = request.form.get('author', quote_obj.author)
                quote_obj.category = request.form.get('category', quote_obj.category)
                quote_obj.is_active = 'is_active' in request.form
                
                db.session.commit()
                flash('Quote updated successfully', 'success')
                log_activity('update_quote', 'quotes', 'Updated quote')
        
        elif action == 'toggle':
            quote_id = request.form.get('quote_id')
            quote_obj = DailyQuote.query.get(quote_id)
            
            if quote_obj:
                quote_obj.is_active = not quote_obj.is_active
                db.session.commit()
                
                status = "activated" if quote_obj.is_active else "deactivated"
                flash(f'Quote {status}', 'warning')
                log_activity('toggle_quote', 'quotes', f'{status} quote')
        
        elif action == 'delete':
            quote_id = request.form.get('quote_id')
            quote_obj = DailyQuote.query.get(quote_id)
            
            if quote_obj:
                db.session.delete(quote_obj)
                db.session.commit()
                flash('Quote deleted', 'warning')
                log_activity('delete_quote', 'quotes', 'Deleted quote')
        
        return redirect(url_for('manage_quotes'))
    
    # Filter quotes
    category_filter = request.args.get('category', 'all')
    status_filter = request.args.get('status', 'active')
    
    query = DailyQuote.query
    
    if category_filter != 'all':
        query = query.filter_by(category=category_filter)
    
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)
    
    quotes = query.order_by(DailyQuote.created_at.desc()).all()
    
    # Get unique categories
    categories = db.session.query(DailyQuote.category).distinct().all()
    categories = [c[0] for c in categories if c[0]]
    
    return render_template('admin/manage_quotes.html', 
                         quotes=quotes,
                         categories=categories,
                         category_filter=category_filter,
                         status_filter=status_filter)

@app.route('/admin/activity-logs')
@login_required
@super_admin_required
def activity_logs():
    """View system activity logs"""
    
    page = request.args.get('page', 1, type=int)
    user_filter = request.args.get('user', 'all')
    action_filter = request.args.get('action', 'all')
    date_filter = request.args.get('date', '')
    
    query = ActivityLog.query
    
    if user_filter != 'all':
        query = query.filter_by(user_id=user_filter)
    
    if action_filter != 'all':
        query = query.filter_by(action=action_filter)
    
    if date_filter:
        try:
            filter_date = datetime.strptime(date_filter, '%Y-%m-%d').date()
            query = query.filter(db.func.date(ActivityLog.created_at) == filter_date)
        except:
            pass
    
    logs = query.order_by(ActivityLog.created_at.desc())\
               .paginate(page=page, per_page=20, error_out=False)
    
    # Get users for filter
    users = User.query.filter(User.activities.any()).all()
    
    # Get unique actions
    actions = db.session.query(ActivityLog.action).distinct().all()
    actions = [a[0] for a in actions if a[0]]
    
    return render_template('admin/activity_logs.html',
                         logs=logs,
                         users=users,
                         actions=actions,
                         user_filter=user_filter,
                         action_filter=action_filter,
                         date_filter=date_filter)

# ============= API ENDPOINTS =============
@app.route('/api/students/<class_name>/<section>')
@login_required
def get_students_by_class(class_name, section):
    """API to get students by class and section"""
    
    # Permission check for teachers
    if current_user.role == 'teacher':
        if not current_user.is_assigned_to(class_name, section):
            return jsonify({'error': 'Not authorized for this class'}), 403
    
    students = Student.query.filter_by(
        class_name=class_name,
        section=section,
        is_active=True
    ).order_by(Student.roll_number).all()
    
    student_list = []
    for student in students:
        student_list.append({
            'id': student.id,
            'roll_number': student.roll_number,
            'name': student.name,
            'father_phone': student.father_phone,
            'mother_phone': student.mother_phone,
            'class_name': student.class_name,
            'section': student.section,
            'photo_url': url_for('static', filename=student.photo) if student.photo else None
        })
    
    return jsonify({'students': student_list})

@app.route('/api/subjects/<class_name>')
@login_required
def get_subjects_by_class(class_name):
    """API to get subjects for a class"""
    
    if current_user.role == 'teacher':
        # Only return subjects assigned to teacher for this class
        subject_ids = current_user.get_assigned_subjects_dict().get(class_name, [])
        if not subject_ids:
            return jsonify({'subjects': []})
        
        subjects = Subject.query.filter(Subject.id.in_(subject_ids)).all()
    else:
        # Super admin gets all subjects
        subjects = Subject.query.all()
    
    subject_list = []
    for subject in subjects:
        subject_list.append({
            'id': subject.id,
            'name': subject.name,
            'code': subject.code
        })
    
    return jsonify({'subjects': subject_list})

@app.route('/api/attendance/check/<date>/<class_name>/<section>/<subject_id>')
@login_required
def check_attendance(date, class_name, section, subject_id):
    """Check if attendance already taken for given date, class, section, subject"""
    
    try:
        attendance_date = datetime.strptime(date, '%Y-%m-%d').date()
    except:
        return jsonify({'error': 'Invalid date format'}), 400
    
    # Check if teacher is assigned
    if current_user.role == 'teacher':
        if not current_user.is_assigned_to(class_name, section, subject_id):
            return jsonify({'error': 'Not authorized'}), 403
    
    # Check attendance session
    session = AttendanceSession.query.filter_by(
        teacher_id=current_user.id,
        class_name=class_name,
        section=section,
        subject_id=subject_id,
        date=attendance_date
    ).first()
    
    if session:
        # Get all attendance for this session
        attendance = Attendance.query.filter_by(
            teacher_id=current_user.id,
            class_name=class_name,
            section=section,
            subject_id=subject_id,
            date=attendance_date
        ).all()
        
        attendance_list = []
        for att in attendance:
            attendance_list.append({
                'student_id': att.student_id,
                'status': att.status,
                'notes': att.notes or ''
            })
        
        return jsonify({
            'exists': True,
            'session_id': session.id,
            'pdf_generated': session.pdf_generated,
            'pdf_url': session.pdf_url,
            'attendance': attendance_list,
            'stats': {
                'total': session.total_students,
                'present': session.present_count,
                'absent': session.absent_count
            }
        })
    
    return jsonify({'exists': False})

@app.route('/api/random-quote')
def random_quote():
    """Get random motivational quote"""
    quote = get_today_quote()
    if quote:
        return jsonify({
            'success': True,
            'quote': quote.quote,
            'author': quote.author,
            'category': quote.category
        })
    return jsonify({'success': False, 'message': 'No quotes available'})

# ============= SMSGATE WEBHOOK =============
@app.route('/webhook/smsgate', methods=['POST'])
def smsgate_webhook():
    """Receive SMS delivery status from SMSGate"""
    try:
        data = request.get_json()
        
        # Process SMSGate webhook data
        message_id = data.get('messageId')
        status = data.get('status', '').lower()
        phone = data.get('phoneNumber')
        
        if message_id:
            sms_log = SMSLog.query.filter_by(message_id=message_id).first()
            if not sms_log and phone:
                # Try to find by phone (most recent)
                sms_log = SMSLog.query.filter_by(phone=phone).order_by(
                    SMSLog.sent_at.desc()
                ).first()
            
            if sms_log:
                # Map SMSGate status to our status
                status_map = {
                    'delivered': 'sent',
                    'sent': 'sent',
                    'failed': 'failed',
                    'queued': 'pending',
                    'sending': 'pending'
                }
                
                sms_log.status = status_map.get(status, status)
                sms_log.updated_at = datetime.now(timezone.utc)
                
                # Update attendance status
                if sms_log.attendance_id:
                    attendance = Attendance.query.get(sms_log.attendance_id)
                    if attendance:
                        attendance.sms_status = status_map.get(status, status)
                
                db.session.commit()
                app.logger.info(f"SMSGate Webhook: Updated SMS status for {phone} -> {status}")
        
        return jsonify({'success': True}), 200
        
    except Exception as e:
        app.logger.error(f"SMSGate Webhook error: {str(e)}")
        return jsonify({'error': str(e)}), 500

# ============= UTILITY FUNCTIONS =============
def get_database_size():
    """Get database file size"""
    db_path = app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
    if os.path.exists(db_path):
        size_bytes = os.path.getsize(db_path)
        # Convert to human readable
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.1f} {unit}"
            size_bytes /= 1024.0
    return "0 B"

def backup_db():
    """Backup database"""
    try:
        db_path = app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')
        if not os.path.exists(db_path):
            return False
        
        # Create backup directory
        backup_dir = os.path.join('instance', 'backups')
        os.makedirs(backup_dir, exist_ok=True)
        
        # Generate backup filename
        timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
        backup_file = os.path.join(backup_dir, f'dewra_backup_{timestamp}.db')
        
        # Copy database file
        import shutil
        shutil.copy2(db_path, backup_file)
        
        # Log backup
        backup_size = os.path.getsize(backup_file)
        backup_log = BackupLog(
            backup_type='manual',
            file_path=backup_file,
            file_size=backup_size,
            status='success',
            details=f'Database backup created: {backup_file}'
        )
        db.session.add(backup_log)
        db.session.commit()
        
        # Clean old backups (keep last 30 days)
        cleanup_old_backups(backup_dir, days=30)
        
        return True
        
    except Exception as e:
        app.logger.error(f"Backup error: {str(e)}")
        
        # Log failure
        backup_log = BackupLog(
            backup_type='manual',
            file_path='',
            file_size=0,
            status='failed',
            details=f'Backup failed: {str(e)}'
        )
        db.session.add(backup_log)
        db.session.commit()
        
        return False

def cleanup_old_backups(backup_dir, days=30):
    """Clean up old backup files"""
    try:
        now = datetime.now(timezone.utc)
        for filename in os.listdir(backup_dir):
            if filename.startswith('dewra_backup_') and filename.endswith('.db'):
                filepath = os.path.join(backup_dir, filename)
                file_time = datetime.fromtimestamp(os.path.getmtime(filepath), tz=timezone.utc)
                
                if (now - file_time).days > days:
                    os.remove(filepath)
                    app.logger.info(f"Removed old backup: {filename}")
    except Exception as e:
        app.logger.error(f"Cleanup error: {str(e)}")

# ============= INITIALIZATION =============
def initialize_system():
    """Initialize system with default data"""
    
    with app.app_context():
        # Create tables
        db.create_all()
        
        # Create super admin if not exists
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
            print("✅ Created super admin: admin@dewra.edu.bd / Admin@2025")
        
        # Create default SMS config if not exists
        if SMSConfig.query.count() == 0:
            sms_config = SMSConfig(
                api_key='',  # Not used for SMSGate
                device_id='',  # Not used for SMSGate
                signing_secret='',  # Not used for SMSGate
                max_concurrent=10,
                rate_limit_per_minute=60,
                enabled=False
            )
            db.session.add(sms_config)
            print("✅ Created default SMS config")
            
            # Check SMSGate configuration
            if SMSGATE_USERNAME and SMSGATE_PASSWORD:
                print("✅ SMSGate credentials found in environment")
            else:
                print("⚠️  SMSGate credentials not configured")
                print("   Set environment variables: SMSGATE_USERNAME and SMSGATE_PASSWORD")
        
        # Create default classes if not exists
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
            print("✅ Created default classes")
        
        # Create default subjects if not exists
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
            print("✅ Created default subjects")
        
        # Create system settings if not exists
        if SystemSettings.query.count() == 0:
            settings = SystemSettings()
            db.session.add(settings)
            print("✅ Created system settings")
        
        # Create default quotes if not exists
        if DailyQuote.query.count() == 0:
            quotes = [
                {
                    'quote': 'প্রত্যেকটা ছাত্র-ছাত্রী বাবা-মার কাছে সন্তান, শিক্ষকের কাছে আদর্শবান একজন ছাত্র, আর আমার কাছে তোমরা নিউক্লিয়ার শক্তি— চাইলে বদলে দিতে পারো সমাজ, রাষ্ট্র, পুরো পৃথিবী।',
                    'author': 'সাইফুল হাওলাদার',
                    'category': 'motivation'
                },
                {
                    'quote': 'Education is the most powerful weapon which you can use to change the world.',
                    'author': 'Nelson Mandela',
                    'category': 'education'
                },
                {
                    'quote': 'The beautiful thing about learning is that no one can take it away from you.',
                    'author': 'B.B. King',
                    'category': 'education'
                },
                {
                    'quote': 'A good teacher can inspire hope, ignite the imagination, and instill a love of learning.',
                    'author': 'Brad Henry',
                    'category': 'teacher'
                },
                {
                    'quote': 'মেধা আর পরিশ্রমের কোনো বিকল্প নেই। পড়ালেখায় সফল হতে হলে এই দুইয়ের সমন্বয় করতে হবে।',
                    'author': '',
                    'category': 'success'
                },
                {
                    'quote': 'Teachers plant the seeds of knowledge that grow forever.',
                    'author': '',
                    'category': 'teacher'
                },
                {
                    'quote': 'যে নিজেকে জানতে চায়, সে বিশ্বকে জানতে পারবে।',
                    'author': 'আলবার্ট আইনস্টাইন',
                    'category': 'motivation'
                }
            ]
            
            for quote_data in quotes:
                quote = DailyQuote(
                    quote=quote_data['quote'],
                    author=quote_data['author'],
                    category=quote_data['category'],
                    is_active=True
                )
                db.session.add(quote)
            print("✅ Created default quotes")
        
        db.session.commit()
        print("🎉 System initialization complete!")

# ============= ERROR HANDLERS =============
@app.errorhandler(404)
def not_found_error(error):
    return render_template('errors/404.html'), 404

@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    return render_template('errors/500.html'), 500

@app.errorhandler(403)
def forbidden_error(error):
    return render_template('errors/403.html'), 403

# ============= STATIC FILES =============
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# ============= MAIN =============
if __name__ == '__main__':
    # Initialize system
    with app.app_context():
        initialize_system()
    
    print("=" * 60)
    print("🎓 Dewra High School Smart Attendance System")
    print("=" * 60)
    print(f"📊 Database: {app.config['SQLALCHEMY_DATABASE_URI']}")
    print(f"🔐 Secret Key: {'✅ Set' if len(app.config['SECRET_KEY']) >= 32 else '⚠️ Weak'}")
    print(f"📁 Upload Folder: {app.config['UPLOAD_FOLDER']}")
    print(f"📱 SMS Service: {'✅ SMSGate' if SMSGATE_USERNAME and SMSGATE_PASSWORD else '⚠️ Not configured'}")
    print("=" * 60)
    print("🌐 Starting server on http://localhost:5000")
    print("👑 Super Admin: admin@dewra.edu.bd")
    print("🔑 Password: Admin@2025")
    print("=" * 60)
    print("💡 Remember: Every student is nuclear energy!")
    print("✨ Made with ❤️ for Dewra High School")
    print("=" * 60)
    
    # Start backup scheduler
    from apscheduler.schedulers.background import BackgroundScheduler
    scheduler = BackgroundScheduler()
    
    # Schedule daily backup at 2 AM
    @scheduler.scheduled_job('cron', hour=2, minute=0)
    def scheduled_backup():
        with app.app_context():
            backup_db()
            print("✅ Scheduled backup completed")
    
    scheduler.start()
    
    # Run the app
    app.run(
        debug=os.getenv('FLASK_DEBUG', 'True').lower() == 'true',
        host='0.0.0.0',
        port=int(os.getenv('PORT', 5000)),
        threaded=True
    )
