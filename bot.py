import os
import re
import time
import requests
from bs4 import BeautifulSoup
import yt_dlp
import logging
# ایمپورت کردن کلاس های جدید از telegram.ext
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# تنظیم لاگینگ
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

class NamavaSeriesDownloader:
    """
    کلاس مدیریت دانلود از نماوا.
    """
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7',
            'Referer': 'https://www.namava.ir/'
        })

    def get_episodes_info(self, series_url):
        try:
            logger.info(f"Fetching series info from {series_url}")
            response = self.session.get(series_url, timeout=20)
            if response.status_code != 200:
                logger.error(f"Failed to fetch page: {response.status_code}")
                return []

            soup = BeautifulSoup(response.text, 'html.parser')
            episodes_links = []
            
            # جستجو برای لینک قسمت ها
            links = soup.find_all('a', href=True)
            for link in links:
                href = link['href']
                if '/episode/' in href or 'episodes' in href:
                    full_link = href if href.startswith('http') else f"https://www.namava.ir{href}"
                    episodes_links.append(full_link)
            
            unique_episodes = list(dict.fromkeys(episodes_links))
            logger.info(f"Found {len(unique_episodes)} episodes.")
            return unique_episodes

        except Exception as e:
            logger.error(f"Error fetching episodes: {e}")
            return []

    def extract_m3u8_from_episode(self, episode_url):
        try:
            logger.info(f"Extracting m3u8 from {episode_url}")
            response = self.session.get(episode_url, timeout=20)
            if response.status_code != 200:
                return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            scripts = soup.find_all('script')
            
            for script in scripts:
                if script.string and 'm3u8' in script.string:
                    match = re.search(r'"(https?://[^"]+\.m3u8[^"]*)"', script.string)
                    if match:
                        return match.group(1)
                    
                    matches = re.findall(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                    if matches:
                        for url in matches:
                            if url.startswith('http'):
                                return url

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

    def download_episode_to_mp4(self, m3u8_url, output_file="output.mp4"):
        """
        دانلود با فرمت محدود شده به 480p
        """
        try:
            logger.info("Starting download with yt-dlp...")
            ydl_opts = {
                # تغییر مهم: محدود کردن کیفیت به 480p
                'format': 'bestvideo[height<=480]+bestaudio/best[height<=480]',
                'outtmpl': output_file,
                'quiet': False,
                'no_warnings': True,
                'retries': 3,
                'fragment_retries': 3
            }
            
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([m3u8_url])
            return True
        except Exception as e:
            logger.error(f"Download failed: {e}")
            return False


# --- شروع بخش Async برای PTB v20+ ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("سلام! 👋\nاسم سریال مورد نظرت رو بفرست تا برات قسمت رندومشو بفرستم.\n\n⬇️ مثال:\nسریال پایتخت")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip().lower()
    
    if not user_input:
        return

    series_url = os.getenv('NAMAVA_URL')
    if not series_url:
        await update.message.reply_text("خطا: لینک سریال در سرور تنظیم نشده است.")
        return

    downloader = NamavaSeriesDownloader()
    
    await update.message.reply_text("🔍 در حال جستجوی قسمت ها...")
    
    episodes = downloader.get_episodes_info(series_url)
    
    if not episodes:
        await update.message.reply_text("😕 متاسفانه قسمت هایی یافت نشد. لطفا لینک سریال را چک کنید.")
        return

    # انتخاب رندوم از قسمت ها
    import random
    random_episode = random.choice(episodes)

    await update.message.reply_text(f"🎬 در حال آماده سازی یک قسمت تصادفی...")
    
    m3u8_link = downloader.extract_m3u8_from_episode(random_episode)
    
    if not m3u8_link:
        await update.message.reply_text("😞 نتوانستم لینک دانلود را پیدا کنم. ممکن است DRM فعال باشد یا ساختار صفحه تغییر کرده باشد.")
        return

    file_path = f"{int(time.time())}.mp4"
    await update.message.reply_text("⬇️ در حال دانلود فایل...")
    
    success = downloader.download_episode_to_mp4(m3u8_link, file_path)
    
    if not success:
        await update.message.reply_text("😞 خطا در دانلود فایل.")
        return

    try:
        # ارسال ویدیو
        # نکته: در نسخه 20+, بهتر است فایل را به صورت binary باز کنیم
        with open(file_path, 'rb') as photo:
            await update.message.reply_video(
                photo, 
                caption=f"🎥 قسمت تصادفی سریال درخواستی شما\n\n📺 {user_input} #Namava"
            )
        
        os.remove(file_path)
        
    except Exception as e:
        logger.error(f"Upload error: {e}")
        await update.message.reply_text("😞 خطا در آپلود فایل.")

def main():
    token = os.getenv('BOT_TOKEN')
    if not token:
        raise ValueError("BOT_TOKEN environment variable is not set")

    # ساخت اپلیکیشن
    app = Application.builder().token(token).build()

    # اضافه کردن هندلرها
    app.add_handler(CommandHandler('start', start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Bot is starting (Async Mode)...")
    app.run_polling()

if __name__ == '__main__':
    main()
