import os
import re
import time
import random
import logging
from typing import Optional

import requests
from bs4 import BeautifulSoup
import yt_dlp
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# تنظیم لاگینگ
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class FilmnetDownloader:
    """
    دانلودر اختصاصی فیلیمو با تمرکز بر کیفیت دقیق 480p
    """
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.filimo.com/',
            'Origin': 'https://www.filimo.com'
        })

    def get_episode_links(self, series_url: str) -> list[str]:
        try:
            res = self.session.get(series_url, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, 'html.parser')
            
            episodes = []
            for a in soup.find_all('a', href=True):
                if '/episode/' in a['href'] or 'episodes' in a['href']:
                    link = a['href']
                    if not link.startswith('http'):
                        link = f"https://www.filimo.com{link}"
                    episodes.append(link)
            
            return list(dict.fromkeys(episodes)) # حذف تکراری
        except Exception as e:
            logger.error(f"Error fetching episodes: {e}")
            return []

    def extract_m3u8(self, episode_url: str) -> Optional[str]:
        try:
            res = self.session.get(episode_url, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, 'html.parser')
            
            # جستجو در اسکریپت ها
            scripts = soup.find_all('script')
            for script in scripts:
                if script.string and '.m3u8' in script.string:
                    matches = re.findall(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                    for m in matches:
                        if m.startswith('http'):
                            return m
            
            # جستجو در تگ video
            video = soup.find('video')
            if video:
                for src in video.find_all('source'):
                    s = src.get('src')
                    if s and '.m3u8' in s:
                        return s
                        
            return None
        except Exception as e:
            logger.error(f"Error extracting m3u8: {e}")
            return None

    def download_video(self, m3u8_url: str, output_path: str) -> bool:
        """
        دانلود دقیق با کیفیت 480p
        """
        ydl_opts = {
            'format': 'bestvideo[height=480]+bestaudio/best[height=480]',
            'outtmpl': output_path,
            'quiet': True,
            'no_warnings': True,
            'retries': 3,
            'fragment_retries': 3,
            'http_headers': {
                'Referer': 'https://www.filimo.com/',
                'Origin': 'https://www.filimo.com'
            }
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([m3u8_url])
            return True
        except Exception as e:
            logger.error(f"Download error: {e}")
            return False


class FilmBot:
    def __init__(self):
        # خواندن توکن از متغیرهای محیطی (Environment Variables)
        # روی Railway باید حتماً BOT_TOKEN رو ست کنی
        self.token = os.getenv('BOT_TOKEN')
        if not self.token:
            raise ValueError("BOT_TOKEN is not set in environment variables!")
            
        self.app = Application.builder().token(self.token).build()
        
        # وضعیت کاربرها (اختیاری، برای مدیریت بهتر)
        self.user_states = {}
        
        # شناسه کانال پیش فرض (اگر ست نشد، در چت ارسال میکنه)
        self.default_channel = os.getenv('CHANNEL_ID') 
        
        self.downloader = FilmnetDownloader()
        self._setup_handlers()
        
    def _setup_handlers(self):
        self.app.add_handler(CommandHandler('start', self.start))
        self.app.add_handler(CommandHandler('help', self.help))
        self.app.add_handler(CommandHandler('setchannel', self.set_channel))
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "سلام! 🎬\n"
            "من ربات دانلود فیلم از فیلیمو هستم.\n"
            "🔹 لینک سریال رو بفرستید.\n"
            "🔹 با /setchannel آیدی کانالتون رو ست کنید."
        )

    async def help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text("فقط لینک سریال رو بفرستید. فقط کیفیت 480p دانلود میشه.")

    async def set_channel(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        args = context.args
        if args:
            channel_id = args[0]
            # ذخیره در حافظه یا دیتابیس (اینجا ساده شده)
            self.default_channel = channel_id
            await update.message.reply_text(f"آیدی کانال روی {channel_id} تنظیم شد.")
        else:
            await update.message.reply_text("مثال: /setchannel @my_channel")

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        text = update.message.text.strip()
        
        # اگر لینک فیلیمو بود
        if 'filimo.com' in text.lower():
            await update.message.reply_text("🔍 در حال پردازش...")
            
            # 1. پیدا کردن قسمت ها
            episodes = self.downloader.get_episode_links(text)
            if not episodes:
                await update.message.reply_text("😕 قسمت ی یافت نشد.")
                return
            
            # 2. انتخاب رندوم
            ep_link = random.choice(episodes)
            await update.message.reply_text("🎬 قسمت تصادفی انتخاب شد. دانلود...")
            
            # 3. استخراج M3U8
            m3u8 = self.downloader.extract_m3u8(ep_link)
            if not m3u8:
                await update.message.reply_text("😞 لینک استریم پیدا نشد.")
                return
            
            # 4. دانلود
            filename = f"{int(time.time())}.mp4"
            success = self.downloader.download_video(m3u8, filename)
            
            if not success:
                await update.message.reply_text("😞 دانلود 480p انجام نشد (شاید کیفیت 480 نداشته باشه).")
                if os.path.exists(filename):
                    os.remove(filename)
                return
            
            # 5. آپلود
            await update.message.reply_text("⬆️ آپلود...")
            
            try:
                # تعیین مقصد: اولویت با کانالی که ست شده، بعد چت خودکار
                target_chat = self.default_channel or update.effective_chat.id
                
                with open(filename, 'rb') as vid:
                    await update.message.bot.send_video(
                        chat_id=target_chat,
                        video=vid,
                        caption=f"🎥 درخواست شما توسط ربات\n📺 کیفیت: 480p"
                    )
                
                os.remove(filename)
                await update.message.reply_text("تمام! 😉")
                
            except Exception as e:
                logger.error(f"Upload error: {e}")
                await update.message.reply_text("خطا در ارسال.")
                if os.path.exists(filename):
                    os.remove(filename)

    def run(self):
        logger.info("Starting Bot on Railway...")
        self.app.run_polling()

if __name__ == '__main__':
    bot = FilmBot()
    bot.run()
