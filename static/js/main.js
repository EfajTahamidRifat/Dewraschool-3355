// Main JavaScript file for Dewra Attendance System

// Toast Notification System
class NotificationSystem {
    static show(message, type = 'info', duration = 5000) {
        const container = document.getElementById('notification-container') || this.createContainer();
        const notification = this.createNotification(message, type);
        
        container.appendChild(notification);
        
        // Auto remove after duration
        setTimeout(() => {
            notification.style.animation = 'slideOut 0.5s ease';
            setTimeout(() => notification.remove(), 500);
        }, duration);
        
        // Add close button functionality
        const closeBtn = notification.querySelector('.notification-close');
        closeBtn.addEventListener('click', () => notification.remove());
    }
    
    static createContainer() {
        const container = document.createElement('div');
        container.id = 'notification-container';
        container.style.cssText = `
            position: fixed;
            top: 20px;
            right: 20px;
            z-index: 9999;
            max-width: 350px;
        `;
        document.body.appendChild(container);
        return container;
    }
    
    static createNotification(message, type) {
        const notification = document.createElement('div');
        notification.className = `notification notification-${type}`;
        notification.style.cssText = `
            background: var(--card-bg);
            border-left: 4px solid;
            border-color: ${this.getColor(type)};
            padding: 15px;
            margin-bottom: 10px;
            border-radius: 8px;
            box-shadow: 0 5px 20px rgba(0,0,0,0.3);
            animation: slideIn 0.5s ease;
            display: flex;
            align-items: flex-start;
            gap: 10px;
        `;
        
        notification.innerHTML = `
            <i class="${this.getIcon(type)}" style="color: ${this.getColor(type)}; font-size: 20px;"></i>
            <div style="flex: 1;">
                <div style="font-weight: 500; margin-bottom: 5px; color: var(--light);">${this.getTitle(type)}</div>
                <div style="color: var(--gray); font-size: 14px;">${message}</div>
            </div>
            <button class="notification-close" style="background: none; border: none; color: var(--gray); cursor: pointer; font-size: 16px;">
                <i class="fas fa-times"></i>
            </button>
        `;
        
        return notification;
    }
    
    static getColor(type) {
        const colors = {
            'success': '#00cc66',
            'error': '#ff3366',
            'warning': '#ffaa00',
            'info': '#00d4ff'
        };
        return colors[type] || colors.info;
    }
    
    static getIcon(type) {
        const icons = {
            'success': 'fas fa-check-circle',
            'error': 'fas fa-exclamation-circle',
            'warning': 'fas fa-exclamation-triangle',
            'info': 'fas fa-info-circle'
        };
        return icons[type] || icons.info;
    }
    
    static getTitle(type) {
        const titles = {
            'success': 'Success',
            'error': 'Error',
            'warning': 'Warning',
            'info': 'Information'
        };
        return titles[type] || titles.info;
    }
}

// Add notification CSS
const notificationCSS = `
@keyframes slideIn {
    from {
        opacity: 0;
        transform: translateX(100%);
    }
    to {
        opacity: 1;
        transform: translateX(0);
    }
}

@keyframes slideOut {
    from {
        opacity: 1;
        transform: translateX(0);
    }
    to {
        opacity: 0;
        transform: translateX(100%);
    }
}
`;

const style = document.createElement('style');
style.textContent = notificationCSS;
document.head.appendChild(style);

// Mobile detection and enhancements
class MobileEnhancer {
    static init() {
        this.detectTouchDevice();
        this.enhanceTouchEvents();
        this.preventZoom();
    }
    
    static detectTouchDevice() {
        const isTouchDevice = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
        document.body.classList.toggle('touch-device', isTouchDevice);
    }
    
    static enhanceTouchEvents() {
        // Add touch feedback to buttons
        document.addEventListener('touchstart', function(e) {
            if (e.target.classList.contains('btn-3d') || 
                e.target.classList.contains('nav-btn') ||
                e.target.classList.contains('attendance-btn')) {
                e.target.style.transform = 'scale(0.95)';
                e.target.style.transition = 'transform 0.1s';
            }
        }, { passive: true });
        
        document.addEventListener('touchend', function(e) {
            if (e.target.classList.contains('btn-3d') || 
                e.target.classList.contains('nav-btn') ||
                e.target.classList.contains('attendance-btn')) {
                e.target.style.transform = '';
            }
        }, { passive: true });
    }
    
    static preventZoom() {
        // Prevent double-tap zoom on mobile
        let lastTouchEnd = 0;
        document.addEventListener('touchend', function(event) {
            const now = (new Date()).getTime();
            if (now - lastTouchEnd <= 300) {
                event.preventDefault();
            }
            lastTouchEnd = now;
        }, false);
    }
}

// Form validation helper
class FormValidator {
    static validateEmail(email) {
        const re = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
        return re.test(email);
    }
    
    static validatePhone(phone) {
        const re = /^[0-9+\-\s()]{10,}$/;
        return re.test(phone);
    }
    
    static validatePassword(password) {
        return password.length >= 6;
    }
    
    static showError(input, message) {
        const formGroup = input.closest('.form-group');
        if (!formGroup) return;
        
        // Remove existing error
        this.removeError(input);
        
        // Add error class
        input.classList.add('error');
        
        // Create error message
        const error = document.createElement('div');
        error.className = 'form-error';
        error.style.cssText = `
            color: #ff3366;
            font-size: 12px;
            margin-top: 5px;
            animation: fadeIn 0.3s ease;
        `;
        error.textContent = message;
        
        formGroup.appendChild(error);
    }
    
    static removeError(input) {
        input.classList.remove('error');
        const formGroup = input.closest('.form-group');
        if (formGroup) {
            const error = formGroup.querySelector('.form-error');
            if (error) error.remove();
        }
    }
    
    static validateForm(form) {
        let isValid = true;
        const inputs = form.querySelectorAll('input[required], select[required], textarea[required]');
        
        inputs.forEach(input => {
            if (!input.value.trim()) {
                this.showError(input, 'This field is required');
                isValid = false;
            } else {
                this.removeError(input);
                
                // Specific validations
                if (input.type === 'email' && !this.validateEmail(input.value)) {
                    this.showError(input, 'Please enter a valid email address');
                    isValid = false;
                }
                
                if (input.type === 'tel' && !this.validatePhone(input.value)) {
                    this.showError(input, 'Please enter a valid phone number');
                    isValid = false;
                }
                
                if (input.type === 'password' && !this.validatePassword(input.value)) {
                    this.showError(input, 'Password must be at least 6 characters');
                    isValid = false;
                }
            }
        });
        
        return isValid;
    }
}

// Date and time utilities
class DateTimeUtils {
    static formatDate(date, format = 'dd/mm/yyyy') {
        const d = new Date(date);
        const day = d.getDate().toString().padStart(2, '0');
        const month = (d.getMonth() + 1).toString().padStart(2, '0');
        const year = d.getFullYear();
        
        if (format === 'dd/mm/yyyy') {
            return `${day}/${month}/${year}`;
        } else if (format === 'yyyy-mm-dd') {
            return `${year}-${month}-${day}`;
        }
        
        return date;
    }
    
    static getCurrentTime() {
        const now = new Date();
        return now.toLocaleTimeString('en-US', { hour12: false });
    }
    
    static getCurrentDate(format = 'dd/mm/yyyy') {
        return this.formatDate(new Date(), format);
    }
    
    static getDayName(date) {
        const days = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
        return days[new Date(date).getDay()];
    }
}

// Local storage helper
class StorageHelper {
    static set(key, value) {
        try {
            localStorage.setItem(key, JSON.stringify(value));
            return true;
        } catch (e) {
            console.error('LocalStorage error:', e);
            return false;
        }
    }
    
    static get(key, defaultValue = null) {
        try {
            const value = localStorage.getItem(key);
            return value ? JSON.parse(value) : defaultValue;
        } catch (e) {
            console.error('LocalStorage error:', e);
            return defaultValue;
        }
    }
    
    static remove(key) {
        localStorage.removeItem(key);
    }
    
    static clear() {
        localStorage.clear();
    }
}

// AJAX helper
class AjaxHelper {
    static async get(url, options = {}) {
        return this.request('GET', url, null, options);
    }
    
    static async post(url, data, options = {}) {
        return this.request('POST', url, data, options);
    }
    
    static async request(method, url, data = null, options = {}) {
        const config = {
            method,
            headers: {
                'Content-Type': 'application/json',
                'X-Requested-With': 'XMLHttpRequest',
                ...options.headers
            },
            ...options
        };
        
        if (data && (method === 'POST' || method === 'PUT' || method === 'PATCH')) {
            config.body = JSON.stringify(data);
        }
        
        try {
            const response = await fetch(url, config);
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            const contentType = response.headers.get('content-type');
            if (contentType && contentType.includes('application/json')) {
                return await response.json();
            } else {
                return await response.text();
            }
            
        } catch (error) {
            console.error('AJAX error:', error);
            throw error;
        }
    }
}

// Initialize all utilities when DOM is loaded
document.addEventListener('DOMContentLoaded', function() {
    // Initialize mobile enhancements
    MobileEnhancer.init();
    
    // Add form validation to all forms
    const forms = document.querySelectorAll('form');
    forms.forEach(form => {
        form.addEventListener('submit', function(e) {
            if (!FormValidator.validateForm(this)) {
                e.preventDefault();
                NotificationSystem.show('Please fix the errors in the form', 'error');
            }
        });
    });
    
    // Add input validation in real-time
    const inputs = document.querySelectorAll('input, select, textarea');
    inputs.forEach(input => {
        input.addEventListener('blur', function() {
            if (this.hasAttribute('required') && !this.value.trim()) {
                FormValidator.showError(this, 'This field is required');
            } else {
                FormValidator.removeError(this);
            }
        });
    });
    
    // Add copy to clipboard functionality
    document.querySelectorAll('.copy-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            const text = this.getAttribute('data-copy');
            if (text) {
                navigator.clipboard.writeText(text)
                    .then(() => NotificationSystem.show('Copied to clipboard', 'success'))
                    .catch(() => NotificationSystem.show('Failed to copy', 'error'));
            }
        });
    });
    
    // Auto-save form data
    const autoSaveForms = document.querySelectorAll('form[data-autosave]');
    autoSaveForms.forEach(form => {
        const formId = form.id || 'form_' + Math.random().toString(36).substr(2, 9);
        const saveKey = 'autosave_' + formId;
        
        // Load saved data
        const savedData = StorageHelper.get(saveKey);
        if (savedData) {
            Object.keys(savedData).forEach(key => {
                const input = form.querySelector(`[name="${key}"]`);
                if (input) {
                    input.value = savedData[key];
                }
            });
        }
        
        // Save on input change
        form.addEventListener('input', function() {
            const formData = {};
            const inputs = this.querySelectorAll('input, select, textarea');
            inputs.forEach(input => {
                if (input.name) {
                    formData[input.name] = input.value;
                }
            });
            StorageHelper.set(saveKey, formData);
        });
        
        // Clear on successful submit
        form.addEventListener('submit', function() {
            StorageHelper.remove(saveKey);
        });
    });
    
    // Add loading state to buttons on click
    document.addEventListener('click', function(e) {
        if (e.target.tagName === 'BUTTON' || e.target.closest('button')) {
            const button = e.target.tagName === 'BUTTON' ? e.target : e.target.closest('button');
            
            if (button.type === 'submit' || button.classList.contains('action-btn')) {
                button.classList.add('loading');
                button.disabled = true;
                
                const originalText = button.innerHTML;
                button.innerHTML = `
                    <i class="fas fa-spinner fa-spin"></i>
                    <span>Processing...</span>
                `;
                
                // Auto reset after 10 seconds (in case of error)
                setTimeout(() => {
                    button.classList.remove('loading');
                    button.disabled = false;
                    button.innerHTML = originalText;
                }, 10000);
            }
        }
    });
    
    // Add responsive table enhancements
    const tables = document.querySelectorAll('table');
    tables.forEach(table => {
        if (table.scrollWidth > table.clientWidth) {
            table.parentElement.classList.add('table-scrollable');
        }
    });
    
    // Add print functionality
    document.querySelectorAll('.print-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            window.print();
        });
    });
    
    // Add keyboard shortcuts help
    document.addEventListener('keydown', function(e) {
        // Ctrl+? for help
        if (e.ctrlKey && e.key === '?') {
            e.preventDefault();
            showKeyboardShortcuts();
        }
    });
    
    function showKeyboardShortcuts() {
        const shortcuts = [
            { key: 'Ctrl + S', action: 'Save current form' },
            { key: 'Ctrl + P', action: 'Print current page' },
            { key: 'Ctrl + ?', action: 'Show this help' },
            { key: 'Esc', action: 'Close modal/dialog' },
            { key: 'F5', action: 'Refresh page' }
        ];
        
        let html = '<div class="shortcuts-modal">';
        html += '<h3><i class="fas fa-keyboard"></i> Keyboard Shortcuts</h3>';
        html += '<table>';
        shortcuts.forEach(shortcut => {
            html += `
                <tr>
                    <td><kbd>${shortcut.key}</kbd></td>
                    <td>${shortcut.action}</td>
                </tr>
            `;
        });
        html += '</table>';
        html += '<button onclick="this.parentElement.remove()" class="close-btn">Close</button>';
        html += '</div>';
        
        const modal = document.createElement('div');
        modal.innerHTML = html;
        modal.style.cssText = `
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: var(--card-bg);
            padding: 30px;
            border-radius: 15px;
            border: 2px solid var(--primary);
            z-index: 10000;
            max-width: 500px;
            width: 90%;
            box-shadow: 0 10px 40px rgba(0,0,0,0.5);
        `;
        
        document.body.appendChild(modal);
        
        // Close on ESC
        const closeModal = () => modal.remove();
        modal.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeModal();
        });
        
        // Close on outside click
        modal.addEventListener('click', (e) => {
            if (e.target === modal) closeModal();
        });
    }
    
    // Add animation to success messages
    const successMessages = document.querySelectorAll('.alert-success');
    successMessages.forEach(message => {
        message.style.animation = 'slideIn 0.5s ease, pulse 2s 3';
    });
    
    // Add tooltips
    const tooltips = document.querySelectorAll('[data-tooltip]');
    tooltips.forEach(element => {
        element.addEventListener('mouseenter', function() {
            const tooltip = document.createElement('div');
            tooltip.className = 'tooltip';
            tooltip.textContent = this.getAttribute('data-tooltip');
            tooltip.style.cssText = `
                position: absolute;
                background: rgba(0,0,0,0.8);
                color: white;
                padding: 5px 10px;
                border-radius: 4px;
                font-size: 12px;
                z-index: 1000;
                white-space: nowrap;
                pointer-events: none;
                transform: translateY(-100%);
                margin-top: -5px;
            `;
            
            this.appendChild(tooltip);
        });
        
        element.addEventListener('mouseleave', function() {
            const tooltip = this.querySelector('.tooltip');
            if (tooltip) tooltip.remove();
        });
    });
    
    // Add smooth scroll to top button
    const scrollToTopBtn = document.createElement('button');
    scrollToTopBtn.innerHTML = '<i class="fas fa-chevron-up"></i>';
    scrollToTopBtn.style.cssText = `
        position: fixed;
        bottom: 80px;
        right: 20px;
        width: 50px;
        height: 50px;
        border-radius: 50%;
        background: linear-gradient(135deg, var(--primary), var(--secondary));
        color: white;
        border: none;
        cursor: pointer;
        display: none;
        align-items: center;
        justify-content: center;
        font-size: 20px;
        box-shadow: 0 5px 20px rgba(0,0,0,0.3);
        z-index: 999;
        transition: all 0.3s;
    `;
    
    scrollToTopBtn.addEventListener('click', () => {
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });
    
    window.addEventListener('scroll', () => {
        if (window.scrollY > 300) {
            scrollToTopBtn.style.display = 'flex';
        } else {
            scrollToTopBtn.style.display = 'none';
        }
    });
    
    document.body.appendChild(scrollToTopBtn);
    
    // Add offline detection
    window.addEventListener('offline', () => {
        NotificationSystem.show('You are offline. Some features may not work.', 'warning', 10000);
    });
    
    window.addEventListener('online', () => {
        NotificationSystem.show('You are back online!', 'success');
    });
    
    // Check initial online status
    if (!navigator.onLine) {
        NotificationSystem.show('You are offline. Some features may not work.', 'warning', 10000);
    }
});

// Global helper functions
window.showNotification = function(message, type = 'info') {
    NotificationSystem.show(message, type);
};

window.showLoader = function() {
    document.getElementById('loader')?.classList.add('active');
};

window.hideLoader = function() {
    document.getElementById('loader')?.classList.remove('active');
};

window.formatDate = function(date, format) {
    return DateTimeUtils.formatDate(date, format);
};

window.copyToClipboard = function(text) {
    navigator.clipboard.writeText(text)
        .then(() => NotificationSystem.show('Copied to clipboard', 'success'))
        .catch(() => NotificationSystem.show('Failed to copy', 'error'));
};

// Export for module usage (if using ES6 modules)
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        NotificationSystem,
        MobileEnhancer,
        FormValidator,
        DateTimeUtils,
        StorageHelper,
        AjaxHelper
    };
}
