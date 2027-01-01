import os
import re
import time
import random
import logging
import asyncio
from typing import Optional

import requests
from bs4 import BeautifulSoup
import yt_dlp
from telegram import Update
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    filters, 
    ContextTypes
)

# تنظیمات لاگینگ برای دیباگ راحت تر
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', 
    level=logging.INFO
)
logger = logging.getLogger(__name__)


class FilmnetDownloader:
    """
    کلاس مخصوص دانلود از فیلیمو
    با تمرکز بر روی استخراج لینک های HLS و محدود کردن کیفیت به 480p دقیق.
    """
    
    def __init__(self):
        self.session = requests.Session()
        # User-Agent معمولی برای اینکه بلاک نشیم
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept-Language': 'fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7',
        })

    def get_episode_links(self, series_url: str) -> list[str]:
        """
        پیدا کردن تمام لینک قسمت های یک سریال در فیلیمو
        """
        try:
            logger.info(f"Fetching episodes from: {series_url}")
            response = self.session.get(series_url, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            episode_links = []
            
            # فیلیمو معمولا لینک قسمت ها رو داخل تگ a با href مشخص داره
            # یا داخل لیست قسمت ها
            links = soup.find_all('a', href=True)
            for link in links:
                href = link['href']
                # تشخیص لینک قسمت: باید شامل episode باشد
                if '/episode/' in href or 'episodes' in href:
                    # تبدیل لینک نسبی به مطلق
                    if not href.startswith('http'):
                        href = f"https://www.filimo.com{href}"
                    episode_links.append(href)
            
            # حذف تکراری ها و مرتب سازی (اختیاری)
            unique_links = list(dict.fromkeys(episode_links))
            logger.info(f"Found {len(unique_links)} episodes.")
            return unique_links
            
        except Exception as e:
            logger.error(f"Error fetching episodes: {e}")
            return []

    def extract_m3u8(self, episode_url: str) -> Optional[str]:
        """
        استخراج لینک m3u8 از صفحه یک قسمت
        """
        try:
            logger.info(f"Extracting m3u8 from: {episode_url}")
            response = self.session.get(episode_url, timeout=20)
            response.raise_for_status()
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # روش ۱: جستجو در اسکریپت ها
            scripts = soup.find_all('script')
            for script in scripts:
                if script.string and '.m3u8' in script.string:
                    # الگوی دقیق برای پیدا کردن URL ها
                    matches = re.findall(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                    for match in matches:
                        if match.startswith('http'):
                            return match
                    
                    # گاهی اوقات لینک ها داخل آبجکت های JSON هستند
                    json_match = re.search(r'"hls"\s*:\s*"([^"]+)"', script.string)
                    if json_match:
                        return json_match.group(1)

            # روش ۲: جستجو در تگ video source
            video_tag = soup.find('video')
            if video_tag:
                sources = video_tag.find_all('source')
                for source in sources:
                    src = source.get('src')
                    if src and '.m3u8' in src:
                        return src
                        
            return None

        except Exception as e:
            logger.error(f"Error extracting m3u8: {e}")
            return None

    def download_and_convert(self, m3u8_url: str, output_file: str) -> bool:
        """
        دانلود با yt-dlp و محدود کردن دقیق به کیفیت 480p
        """
        try:
            logger.info("Starting download...")
            
            # نکته کلیدی برای 480 دقیق:
            # ما فرمتی رو میخوایم که ارتفاعش دقیقاً 480 باشه.
            # اگر کیفیت 480 نباشه (مثلا 360 یا 720)، دانلود نمیشه.
            ydl_opts = {
                # فرمت: بهترین ویدیویی که ارتفاعش 480 هست + بهترین صدا
                # علامت ! قبل از height یعنی "فقط همون مقدار دقیق"
                'format': 'bestvideo[height=480]+bestaudio/best[height=480]',
                'outtmpl': output_file,
                'quiet': False,
                'no_warnings': True,
                'retries': 3,
                'fragment_retries': 3,
                # گاهی فیلیمو نیاز به referer داره
                'http_headers': {
                    'Referer': 'https://www.filimo.com/',
                    'Origin': 'https://www.filimo.com'
                }
            }
            
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info_dict = ydl.extract_info(m3u8_url, download=True)
                
            return True
            
        except Exception as e:
            logger.error(f"Download failed: {e}")
            return False


class FilmnetBot:
    def __init__(self):
        self.token = os.getenv('BOT_TOKEN')
        if not self.token:
            raise ValueError("BOT_TOKEN environment variable is not set")
            
        self.app = Application.builder().token(self.token).build()
        
        # ذخیره وضعیت کاربر
        self.user_state = {}
        
        # شناسه کانال (می تونی چندتا کانال هم داشته باشی با دیکشنری)
        self.channel_id = None
        
        self.downloader = FilmnetDownloader()
        
        self._setup_handlers()
        
    def _setup_handlers(self):
        # دستورات
        self.app.add_handler(CommandHandler('start', self.start_cmd))
        self.app.add_handler(CommandHandler('help', self.help_cmd))
        self.app.add_handler(CommandHandler('setchannel', self.set_channel_cmd))
        
        # هندلر متن (برای دریافت لینک سریال)
        self.app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_text))
        
    async def start_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "سلام! 👋\n"
            "من ربات دانلود فیلم از فیلیمو هستم.\n\n"
            "🔹 برای شروع، لینک سریال مورد نظرت رو بفرست.\n"
            "🔹 برای تعیین کانال مقصد، دستور /setchannel رو بزن.\n\n"
            "نکته: فقط کیفیت 480p دانلود میشه."
        )
        
    async def help_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "📜 راهنما:\n"
            "1. لینک سریال فیلیمو رو بفرستید.\n"
            "2. ربات قسمت رندوم رو دانلود و ارسال میکنه.\n"
            "3. با /setchannel آیدی کانال خودتون رو ست کنید."
        )

    async def set_channel_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # گرفتن آیدی کانال از پیام بعدی یا مستقیم
        # اینجا فرض میکنیم کاربر آیدی کانال رو میفرسته
        # یا اگر کانال رو اد کرده، خودش آیدی رو میگیره (ساده سازی شده)
        args = context.args
        if args:
            self.channel_id = args[0]
            await update.message.reply_text(f"آیدی کانال روی {self.channel_id} تنظیم شد.")
        else:
            await update.message.reply_text("لطفا آیدی کانال رو بفرستید. مثال: @my_channel یا -1001234567890")

    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        message_text = update.message.text.strip()
        
        # اگر کاربر در حالت انتظار برای کانال بود
        if self.user_state.get(user_id) == 'waiting_for_channel':
            self.channel_id = message_text
            self.user_state[user_id] = None
            await update.message.reply_text("آیدی کانال ثبت شد. حالا لینک سریال رو بفرست.")
            return

        # اگر لینک سریال فرستاده شد
        if 'filimo.com' in message_text.lower():
            await update.message.reply_text("🔍 در حال پردازش لینک...")
            
            # پیدا کردن قسمت ها
            episodes = self.downloader.get_episode_links(message_text)
            
            if not episodes:
                await update.message.reply_text("😕 قسمت هایی یافت نشد. لطفا لینک درست رو بفرست.")
                return
            
            # انتخاب رندوم
            random_episode = random.choice(episodes)
            await update.message.reply_text("🎬 قسمت تصادفی انتخاب شد. در حال دانلود...")
            
            # استخراج m3u8
            m3u8_link = self.downloader.extract_m3u8(random_episode)
            
            if not m3u8_link:
                await update.message.reply_text("😞 لینک استریم پیدا نشد. ممکنه DRM فعال باشه.")
                return
            
            # دانلود
            file_path = f"{int(time.time())}.mp4"
            success = self.downloader.download_and_convert(m3u8_link, file_path)
            
            if not success:
                await update.message.reply_text("😞 دانلود با کیفیت 480p انجام نشد. شاید اون قسمت کیفیت 480 نداشته باشه.")
                if os.path.exists(file_path):
                    os.remove(file_path)
                return
            
            # آپلود در کانال یا چت
            await update.message.reply_text("⬆️ در حال آپلود...")
            
            try:
                target_chat = self.channel_id or update.effective_chat.id
                
                with open(file_path, 'rb') as video:
                    await self.app.bot.send_video(
                        chat_id=target_chat,
                        video=video,
                        caption=f"🎥 قسمت تصادفی از فیلیمو\n\n📺 درخواست شده توسط: {update.effective_user.first_name}"
                    )
                
                # پاک کردن فایل محلی
                os.remove(file_path)
                await update.message.reply_text("تمام شد! 😉")
                
            except Exception as e:
                logger.error(f"Upload error: {e}")
                await update.message.reply_text("خطا در آپلود.")
                if os.path.exists(file_path):
                    os.remove(file_path)

    def run(self):
        logger.info("Bot starting...")
        self.app.run_polling()


if __name__ == '__main__':
    bot = FilmnetBot()
    bot.run()
