# language: Python, file: telegram_uploader.py, runtime: 3.10+
import os
import uuid
import sys
import asyncio
import yt_dlp
import shutil
from datetime import datetime
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, MessageHandler, filters, CommandHandler
from werkzeug.utils import secure_filename

from app import app, db, Post, User, Comment, Notification, Setting

print("="*40)
print("      TELEGRAM ADMIN COMMAND CENTER")
print("="*40)

if len(sys.argv) > 2:
    BOT_TOKEN = sys.argv[1]
    AUTHORIZED_CHAT_ID = int(sys.argv[2])
else:
    BOT_TOKEN = input("Masukkan Token Bot Telegram: ").strip()
    try:
        AUTHORIZED_CHAT_ID = int(input("Masukkan ID Telegram Admin (angka): ").strip())
    except ValueError:
        print("[!] ID Telegram harus berupa angka!")
        sys.exit(1)

UPLOAD_FOLDER = 'uploads_secure'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def is_admin(update: Update):
    return update.effective_chat.id == AUTHORIZED_CHAT_ID

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return await update.message.reply_text("Akses ditolak.")
    await update.message.reply_text(
        "🕵️‍♂️ *Admin Command Center*\n\n"
        "`/stats` - Statistik website\n"
        "`/list` - 10 video terbaru\n"
        "`/hapus <id>` - Hapus video\n"
        "`/premium <username>` - Set Premium\n"
        "`/scrape <url> | Judul` - Curi video dari situs lain\n"
        "`/broadcast <pesan>` - Kirim notif ke semua user\n"
        "`/maintenance on/off` - Matiin/nyalain website\n"
        "`/backup` - Ambil file backup database\n"
        "`/pin <id>` - Pin video ke paling atas beranda\n\n"
        "*Upload Manual:*\n"
        "Kirim video dengan caption: `Judul | Kategori | premium`",
        parse_mode='Markdown'
    )

async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    with app.app_context():
        total_users = User.query.count()
        total_posts = Post.query.count()
        total_views = db.session.query(db.func.sum(Post.views)).scalar() or 0
        top_post = Post.query.order_by(Post.views.desc()).first()
        top_title = top_post.title if top_post else "-"
        top_views = top_post.views if top_post else 0
    await update.message.reply_text(
        f"📊 *Statistik Website*\n\nTotal Pengguna: {total_users}\nTotal Video: {total_posts}\nTotal Views: {total_views}\n\n🏆 *Terpopuler:*\n{top_title} ({top_views} views)",
        parse_mode='Markdown'
    )

async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    with app.app_context():
        posts = Post.query.order_by(Post.is_pinned.desc(), Post.created_at.desc()).limit(10).all()
        if not posts: return await update.message.reply_text("Belum ada video.")
        text = "🎬 *10 Video Terbaru:*\n\n"
        for p in posts:
            prem = " [Prem]" if p.is_premium else ""
            pin = " 📌" if p.is_pinned else ""
            text += f"`#{p.id}` - {p.title}{prem}{pin}\n"
    await update.message.reply_text(text, parse_mode='Markdown')

# --- FITUR PIN ---
async def cmd_pin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    if not context.args: return await update.message.reply_text("Format: `/pin <id>`")
    try: post_id = int(context.args[0])
    except: return await update.message.reply_text("ID harus angka.")
    
    with app.app_context():
        post = Post.query.get(post_id)
        if not post: return await update.message.reply_text(f"Video ID #{post_id} gak ada.")
        post.is_pinned = not post.is_pinned
        db.session.commit()
        status = "di-PIN ke beranda" if post.is_pinned else "di-Unpin"
    await update.message.reply_text(f"✅ Video *{post.title}* berhasil {status}.", parse_mode='Markdown')

async def cmd_hapus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    if not context.args: return await update.message.reply_text("Format: `/hapus <id>`")
    try: post_id = int(context.args[0])
    except: return await update.message.reply_text("ID harus angka.")
    with app.app_context():
        post = Post.query.get(post_id)
        if not post: return await update.message.reply_text(f"Video ID #{post_id} gak ada.")
        title = post.title
        if post.video_url and post.video_url.startswith('/uploads_secure/'):
            filepath = os.path.join(UPLOAD_FOLDER, post.video_url.split('/')[-1])
            if os.path.exists(filepath): os.remove(filepath)
        Comment.query.filter_by(post_id=post.id).delete()
        db.session.delete(post)
        db.session.commit()
    await update.message.reply_text(f"✅ Video *{title}* dihapus.", parse_mode='Markdown')

async def cmd_premium(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update) or not context.args: return
    username = context.args[0].replace("@", "")
    with app.app_context():
        user = User.query.filter_by(username=username).first()
        if not user: return await update.message.reply_text(f"User `{username}` gak ada.", parse_mode='Markdown')
        user.is_premium = True
        db.session.commit()
    await update.message.reply_text(f"✅ *{username}* jadi Premium.", parse_mode='Markdown')

async def cmd_scrape(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    args_text = " ".join(context.args)
    parts = [p.strip() for p in args_text.split('|')]
    if len(parts) < 1:
        return await update.message.reply_text("Format: `/scrape <url> | Judul`", parse_mode='Markdown')
    
    target_url = parts[0]
    title = parts[1] if len(parts) > 1 else "Video Scraped"
    status_msg = await update.message.reply_text(f"🔍 Menganalisis URL...")
    try:
        filename = f"{uuid.uuid4().hex}.mp4"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        ydl_opts = {'format': 'best[ext=mp4]/best', 'outtmpl': filepath, 'quiet': True, 'no_warnings': True}
        def download_video():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl: ydl.download([target_url])
        await status_msg.edit_text("⬇️ Mengunduh video...")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, download_video)
        if not os.path.exists(filepath): return await status_msg.edit_text("❌ Gagal: File tidak ditemukan.")
        with app.app_context():
            new_post = Post(title=title, description="Scraped video", video_url=f"/uploads_secure/{filename}", is_premium=False, category="Scraped")
            db.session.add(new_post)
            db.session.commit()
            post_id = new_post.id
        await status_msg.edit_text(f"✅ *Berhasil di-scrape!* ID: #{post_id}", parse_mode='Markdown')
    except Exception as e:
        await status_msg.edit_text(f"❌ Gagal Scrape: {str(e)[:200]}")

async def cmd_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    msg = " ".join(context.args)
    if not msg: return await update.message.reply_text("Format: `/broadcast <pesan>`")
    with app.app_context():
        users = User.query.all()
        for u in users:
            db.session.add(Notification(user_id=u.id, message=msg, link="/"))
        db.session.commit()
    await update.message.reply_text(f"✅ Pesan broadcast terkirim ke {len(users)} user.")

async def cmd_maintenance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update) or not context.args: return
    mode = context.args[0].lower()
    with app.app_context():
        s = Setting.query.filter_by(key='maintenance').first()
        if mode == 'on': s.value = '1'
        elif mode == 'off': s.value = '0'
        else: return await update.message.reply_text("Gunakan: `/maintenance on` atau `/maintenance off`")
        db.session.commit()
    await update.message.reply_text(f"✅ Maintenance Mode: {mode.upper()}")

async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    with app.app_context():
        db_path = os.path.join(app.instance_path, 'site.db')
        backup_path = os.path.join('backups', f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
        if os.path.exists(db_path):
            shutil.copy2(db_path, backup_path)
            await update.message.reply_document(document=open(backup_path, 'rb'), filename="backup.db")
        else:
            await update.message.reply_text("❌ Database tidak ditemukan.")

async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    msg = update.message
    video = msg.video
    if not video: return await msg.reply_text("Tolong kirim video.")
    caption = msg.caption or "Video Tanpa Judul"
    parts = [p.strip() for p in caption.split('|')]
    title = parts[0] if len(parts) > 0 else "Video Tanpa Judul"
    category = parts[1] if len(parts) > 1 else "Umum"
    is_premium = len(parts) > 2 and parts[2].lower() == 'premium'

    status_msg = await msg.reply_text("Menerima video... Mengunduh ke server.")
    try:
        tg_file = await context.bot.get_file(video.file_id)
        filename = f"{uuid.uuid4().hex}_{secure_filename(tg_file.file_path.split('/')[-1])}"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        await tg_file.download_to_drive(filepath)
        
        await status_msg.edit_text("Menyimpan ke database...")
        with app.app_context():
            new_post = Post(title=title, category=category, video_url=f"/uploads_secure/{filename}", is_premium=is_premium)
            db.session.add(new_post)
            db.session.commit()
            post_id = new_post.id
        await status_msg.edit_text(f"✅ Berhasil dipublikasikan!\nID: #{post_id}")
    except Exception as e:
        await status_msg.edit_text(f"Gagal mengunggah: {str(e)}")

def main():
    print("[*] Menyalakan Bot Command Center...")
    try: loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    application = ApplicationBuilder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("stats", cmd_stats))
    application.add_handler(CommandHandler("list", cmd_list))
    application.add_handler(CommandHandler("pin", cmd_pin))
    application.add_handler(CommandHandler("hapus", cmd_hapus))
    application.add_handler(CommandHandler("premium", cmd_premium))
    application.add_handler(CommandHandler("scrape", cmd_scrape))
    application.add_handler(CommandHandler("broadcast", cmd_broadcast))
    application.add_handler(CommandHandler("maintenance", cmd_maintenance))
    application.add_handler(CommandHandler("backup", cmd_backup))
    application.add_handler(MessageHandler(filters.VIDEO & filters.Chat(AUTHORIZED_CHAT_ID), handle_video))
    application.run_polling()

if __name__ == '__main__':
    main()
