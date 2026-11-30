# language: Python, file: app.py, runtime: 3.10+
import os
import uuid
import shutil
import psutil
import requests
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, abort, send_file
from flask_sqlalchemy import SQLAlchemy
from flask_socketio import SocketIO, emit
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['SECRET_KEY'] = 'luxury-secret-key-change-this'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads_secure'
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 1024

app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
limiter = Limiter(get_remote_address, app=app, default_limits=["200 per day", "50 per hour"], storage_uri="memory://")
socketio = SocketIO(app, cors_allowed_origins="*")

TELEGRAM_BOT_TOKEN = "8982218322:AAFu-AjqNIgo-gzjeTarh1F-3oWy-pc1ym4" 
TELEGRAM_CHAT_ID = "8890946249"
TELEGRAM_ADMIN_LINK = "https://t.me/Rizzfixmerah"

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs('static/thumbnails', exist_ok=True)
os.makedirs('backups', exist_ok=True)

db = SQLAlchemy(app)

class Setting(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)
    value = db.Column(db.Text)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), default='user')
    is_premium = db.Column(db.Boolean, default=False)
    profile_pic = db.Column(db.String(500), default='default.png')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    def set_password(self, pw): self.password_hash = generate_password_hash(pw)
    def check_password(self, pw): return check_password_hash(self.password_hash, pw)
    @property
    def is_admin(self): return self.role == 'admin'

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    video_url = db.Column(db.String(1000))
    thumbnail_url = db.Column(db.String(500))
    category = db.Column(db.String(50), default="Umum")
    is_premium = db.Column(db.Boolean, default=False)
    is_pinned = db.Column(db.Boolean, default=False) # Fitur Baru: Pin Beranda
    views = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Voucher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    is_used = db.Column(db.Boolean, default=False)
    used_by = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref=db.backref('chats', lazy=True))

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref=db.backref('comments', lazy=True))
    replies = db.relationship('Comment', backref=db.backref('parent', remote_side=[id]), lazy=True)

class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    action = db.Column(db.String(200), nullable=False)
    ip_address = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref=db.backref('logs', lazy=True))

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255), default="#")
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref=db.backref('notifications', lazy=True))

class WatchHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    watched_at = db.Column(db.DateTime, default=datetime.utcnow)
    post = db.relationship('Post')

class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    post = db.relationship('Post')

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=True)
    comment_id = db.Column(db.Integer, db.ForeignKey('comment.id'), nullable=True)
    reason = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def log_action(action_text):
    user_id = session.get('user_id')
    ip = request.remote_addr or "Unknown"
    db.session.add(AuditLog(user_id=user_id, action=action_text, ip_address=ip))
    db.session.commit()

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session: return redirect(url_for('login'))
        user = User.query.get(session['user_id'])
        if not user or not user.is_admin: return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated

@app.context_processor
def inject_globals():
    settings = {s.key: s.value for s in Setting.query.all()}
    unread_count = 0
    if 'user_id' in session:
        unread_count = Notification.query.filter_by(user_id=session['user_id'], is_read=False).count()
    return dict(web_settings=settings, unread_notifs=unread_count)

@app.before_request
def check_maintenance():
    settings = {s.key: s.value for s in Setting.query.all()}
    if settings.get('maintenance') == '1':
        if request.path not in ['/login', '/static/css/style_v2.css'] and not session.get('is_admin'):
            return "Website sedang dalam perbaikan (Maintenance Mode).", 503

@app.route('/')
def index():
    if not session.get('age_verified'): return render_template('age_gate.html')
    q = request.args.get('q', '').strip()
    cat = request.args.get('kategori', '').strip()
    query = Post.query
    if q: query = query.filter(Post.title.ilike(f'%{q}%'))
    if cat: query = query.filter_by(category=cat)
    # Urutkan: Pinned dulu, baru tanggal terbaru
    posts = query.order_by(Post.is_pinned.desc(), Post.created_at.desc()).all()
    categories = db.session.query(Post.category).distinct().all()
    categories = [c[0] for c in categories if c[0]]
    return render_template('index.html', posts=posts, categories=categories, current_cat=cat, search_q=q)

@app.route('/verify-age', methods=['POST'])
def verify_age():
    if request.form.get('confirm') == 'yes': session['age_verified'] = True
    return redirect(url_for('index'))

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("5 per minute") 
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form.get('username')).first()
        if user and user.check_password(request.form.get('password', '')):
            session['user_id'] = user.id
            session['username'] = user.username
            session['is_admin'] = user.is_admin
            session['is_premium'] = user.is_premium
            log_action(f"Login berhasil")
            return redirect(url_for('index'))
        flash('Username atau sandi salah.', 'error')
    return render_template('login.html', admin_link=TELEGRAM_ADMIN_LINK)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password: return redirect(url_for('register'))
        if User.query.filter_by(username=username).first():
            flash('Username sudah dipakai.', 'error'); return redirect(url_for('register'))
        new_user = User(username=username, role='user')
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        admin = User.query.filter_by(role='admin').first()
        if admin:
            db.session.add(Notification(user_id=admin.id, message=f"User baru mendaftar: {username}", link="/admin"))
            db.session.commit()
        log_action(f"User baru mendaftar: {username}")
        flash('Berhasil. Silakan masuk.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
def logout():
    log_action("Logout")
    session.clear()
    return redirect(url_for('index'))

@app.route('/video/<filename>')
def stream_video(filename):
    if not session.get('user_id') or not session.get('age_verified'): abort(403)
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/watch/<int:post_id>')
def watch(post_id):
    if not session.get('age_verified'): return redirect(url_for('index'))
    if not session.get('user_id'):
        flash('Masuk dulu untuk menonton.', 'error'); return redirect(url_for('login'))
    post = Post.query.get_or_404(post_id)
    if post.is_premium and not session.get('is_premium') and not session.get('is_admin'):
        flash('Konten ini khusus member premium.', 'error'); return redirect(url_for('index'))
    
    hist = WatchHistory.query.filter_by(user_id=session['user_id'], post_id=post.id).first()
    if not hist:
        db.session.add(WatchHistory(user_id=session['user_id'], post_id=post.id))
    else:
        hist.watched_at = datetime.utcnow()
    
    post.views += 1
    db.session.commit()
    
    video_src = post.video_url
    if video_src.startswith('/uploads_secure/'):
        filename = video_src.split('/')[-1]
        video_src = url_for('stream_video', filename=filename)
        
    comments = Comment.query.filter_by(post_id=post.id, parent_id=None).order_by(Comment.created_at.desc()).all()
    is_fav = Favorite.query.filter_by(user_id=session['user_id'], post_id=post.id).first() is not None
    
    return render_template('watch.html', post=post, video_src=video_src, comments=comments, is_fav=is_fav)

@app.route('/favorite/<int:post_id>', methods=['POST'])
def toggle_favorite(post_id):
    if not session.get('user_id'): return redirect(url_for('login'))
    fav = Favorite.query.filter_by(user_id=session['user_id'], post_id=post_id).first()
    if fav: db.session.delete(fav)
    else: db.session.add(Favorite(user_id=session['user_id'], post_id=post_id))
    db.session.commit()
    return redirect(url_for('watch', post_id=post_id))

@app.route('/comment/<int:post_id>', methods=['POST'])
def add_comment(post_id):
    if not session.get('user_id'): return redirect(url_for('login'))
    content = request.form.get('content', '').strip()
    parent_id = request.form.get('parent_id')
    if content:
        c = Comment(post_id=post_id, user_id=session['user_id'], content=content, parent_id=parent_id if parent_id else None)
        db.session.add(c)
        db.session.commit()
        log_action(f"Komentar ditambahkan")
    return redirect(url_for('watch', post_id=post_id))

@app.route('/report', methods=['POST'])
def submit_report():
    if not session.get('user_id'): return redirect(url_for('login'))
    reason = request.form.get('reason')
    post_id = request.form.get('post_id')
    db.session.add(Report(reporter_id=session['user_id'], post_id=post_id, reason=reason))
    db.session.commit()
    flash('Laporan terkirim ke Admin.', 'success')
    return redirect(url_for('watch', post_id=post_id))

@app.route('/library')
def library():
    if not session.get('user_id'): return redirect(url_for('login'))
    history = WatchHistory.query.filter_by(user_id=session['user_id']).order_by(WatchHistory.watched_at.desc()).limit(10).all()
    favorites = Favorite.query.filter_by(user_id=session['user_id']).order_by(Favorite.created_at.desc()).all()
    return render_template('library.html', history=history, favorites=favorites)

@app.route('/notifications')
def notifications():
    if not session.get('user_id'): return redirect(url_for('login'))
    notifs = Notification.query.filter_by(user_id=session['user_id']).order_by(Notification.created_at.desc()).all()
    for n in notifs: n.is_read = True
    db.session.commit()
    return render_template('notifications.html', notifications=notifs)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if not session.get('user_id'): return redirect(url_for('login'))
    user = User.query.get(session['user_id'])
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'change_password':
            old_pw = request.form.get('old_password')
            new_pw = request.form.get('new_password')
            if user.check_password(old_pw):
                user.set_password(new_pw)
                db.session.commit()
                flash('Sandi diubah.', 'success')
            else: flash('Sandi lama salah.', 'error')
        elif action == 'update_avatar':
            file = request.files.get('avatar')
            if file and file.filename:
                if file.content_type not in ['image/jpeg', 'image/png']:
                    flash('Format harus JPG/PNG.', 'error'); return redirect(url_for('profile'))
                filename = f"avatar_{user.id}_{uuid.uuid4().hex[:4]}.png"
                file.save(os.path.join('static/thumbnails', filename))
                user.profile_pic = filename
                db.session.commit()
                flash('Foto profil diperbarui.', 'success')
        elif action == 'delete_account':
            if user.role != 'admin':
                db.session.delete(user); db.session.commit(); session.clear(); return redirect(url_for('index'))
        return redirect(url_for('profile'))
    return render_template('profile.html', user=user)

@app.route('/chat')
def chat():
    if not session.get('user_id'): return redirect(url_for('login'))
    messages = ChatMessage.query.order_by(ChatMessage.created_at.asc()).limit(50).all()
    return render_template('chat.html', messages=messages)

@socketio.on('send_message')
def handle_message(data):
    if 'user_id' not in session: return
    content = data.get('message', '').strip()
    if not content: return
    user = User.query.get(session['user_id'])
    db.session.add(ChatMessage(user_id=user.id, content=content))
    db.session.commit()
    emit('receive_message', {
        'username': user.username, 'is_admin': user.is_admin,
        'content': content, 'time': datetime.utcnow().strftime('%H:%M')
    }, broadcast=True)

@app.route('/admin')
@admin_required
def admin_dashboard():
    posts = Post.query.order_by(Post.created_at.desc()).all()
    vouchers = Voucher.query.order_by(Voucher.created_at.desc()).all()
    users = User.query.all()
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(20).all()
    reports = Report.query.filter_by(status='pending').all()
    
    try: cpu_usage = psutil.cpu_percent(interval=None)
    except: cpu_usage = 0
    try: ram_percent = psutil.virtual_memory().percent
    except: ram_percent = 0
    try: disk_percent = psutil.disk_usage('/').percent
    except: 
        st = os.statvfs('/')
        disk_percent = round((st.f_bavail / st.f_blocks) * 100, 1)

    return render_template('admin.html', posts=posts, vouchers=vouchers, users=users, logs=logs, reports=reports,
                           total_views=db.session.query(db.func.sum(Post.views)).scalar() or 0,
                           cpu=cpu_usage, ram_percent=ram_percent, disk_percent=disk_percent)

@app.route('/admin/resolve_report/<int:r_id>', methods=['POST'])
@admin_required
def resolve_report(r_id):
    r = Report.query.get_or_404(r_id)
    r.status = 'resolved'
    db.session.commit()
    flash('Laporan ditandai selesai.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/settings', methods=['POST'])
@admin_required
def admin_settings():
    keys = ['site_name', 'seo_desc', 'maintenance']
    for key in keys:
        val = '1' if (key == 'maintenance' and request.form.get('maintenance')) else ('0' if key == 'maintenance' else request.form.get(key, ''))
        setting = Setting.query.filter_by(key=key).first()
        if setting: setting.value = val
        else: db.session.add(Setting(key=key, value=val))
    db.session.commit()
    log_action("Mengubah pengaturan website")
    flash('Pengaturan disimpan.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/backup')
@admin_required
def backup_db():
    db_path = os.path.join(app.instance_path, 'site.db')
    backup_name = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    backup_path = os.path.join('backups', backup_name)
    if os.path.exists(db_path):
        shutil.copy2(db_path, backup_path)
        log_action("Mendownload backup database")
        return send_file(backup_path, as_attachment=True)
    flash('Database tidak ditemukan.', 'error')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/change_role/<int:user_id>', methods=['POST'])
@admin_required
def change_role(user_id):
    target_user = User.query.get_or_404(user_id)
    new_role = request.form.get('role')
    if new_role in ['user', 'moderator', 'admin']:
        target_user.role = new_role
        db.session.commit()
        log_action(f"Mengubah role {target_user.username} ke {new_role}")
        flash(f'Role diubah.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/upload', methods=['POST'])
@admin_required
def admin_upload():
    title = request.form.get('title', '').strip()
    category = request.form.get('category', 'Umum').strip()
    is_premium = request.form.get('is_premium') == 'on'
    source_type = request.form.get('source_type', 'file')
    if not title: return redirect(url_for('admin_dashboard'))
    final_video_url = ""
    if source_type == 'url':
        final_video_url = request.form.get('video_url', '').strip()
    else:
        video = request.files.get('video')
        if video:
            vid_filename = f"{uuid.uuid4().hex}_{secure_filename(video.filename)}"
            video.save(os.path.join(app.config['UPLOAD_FOLDER'], vid_filename))
            final_video_url = f"/uploads_secure/{vid_filename}"
    thumb_url = None
    thumb_file = request.files.get('thumbnail')
    thumb_url_input = request.form.get('thumbnail_url', '').strip()
    if thumb_file and thumb_file.filename:
        thumb_filename = f"{uuid.uuid4().hex}_{secure_filename(thumb_file.filename)}"
        thumb_file.save(os.path.join('static/thumbnails', thumb_filename))
        thumb_url = f"/static/thumbnails/{thumb_filename}"
    elif thumb_url_input: thumb_url = thumb_url_input
    db.session.add(Post(title=title, description=request.form.get('description', ''), video_url=final_video_url, thumbnail_url=thumb_url, is_premium=is_premium, category=category))
    db.session.commit()
    log_action(f"Upload video: {title}")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/gen_voucher', methods=['POST'])
@admin_required
def gen_voucher():
    code = f"LUXE-{uuid.uuid4().hex[:6].upper()}"
    db.session.add(Voucher(code=code))
    db.session.commit()
    log_action(f"Generate voucher: {code}")
    flash(f'Voucher dibuat.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/delete/<int:post_id>', methods=['POST'])
@admin_required
def admin_delete(post_id):
    post = Post.query.get_or_404(post_id)
    if post.video_url and post.video_url.startswith('/uploads_secure/'):
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], post.video_url.split('/')[-1])
        if os.path.exists(filepath): os.remove(filepath)
    Comment.query.filter_by(post_id=post.id).delete()
    db.session.delete(post)
    db.session.commit()
    log_action(f"Hapus video: {post.title}")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/delete_voucher/<int:v_id>', methods=['POST'])
@admin_required
def delete_voucher(v_id):
    v = Voucher.query.get_or_404(v_id)
    db.session.delete(v)
    db.session.commit()
    return redirect(url_for('admin_dashboard'))

@app.route("/admin/pin/<int:post_id>", methods=["POST"])
@admin_required
def admin_pin(post_id):
    post = Post.query.get_or_404(post_id)
    post.is_pinned = not post.is_pinned
    db.session.commit()
    status = "di-pin ke beranda" if post.is_pinned else "di-unpin"
    log_action(f"Video {post.title} {status}")
    flash(f"Video berhasil {status}.", "success")
    return redirect(url_for("admin_dashboard"))

with app.app_context():
    db.create_all()
    if not Setting.query.filter_by(key='site_name').first():
        db.session.add(Setting(key='site_name', value='18+ DEWASA'))
        db.session.add(Setting(key='seo_desc', value='Platform video premium eksklusif.'))
        db.session.add(Setting(key='maintenance', value='0'))
        db.session.commit()
    if not User.query.filter_by(username='admin').first():
        admin = User(username='admin', role='admin', is_premium=True)
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.commit()

if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
socketio.run(app, host='0.0.0.0', port=port, debug=False, allow_unsafe_werkzeug=True)
