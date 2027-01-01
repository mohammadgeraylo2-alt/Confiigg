import os
import re
import time
import requests
from bs4 import BeautifulSoup
import yt_dlp
import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# تنظیم لاگینگ برای دیباگ راحت تر در ریلوی
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

class NamavaSeriesDownloader:
    """
    کلاس مدیریت دانلود از نماوا.
    """
    def __init__(self):
        self.session = requests.Session()
        # هدرهایی شبیه به مرورگر کروم برای جلوگیری از بلاک شدن
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7',
            'Referer': 'https://www.namava.ir/'
        })

    def get_episodes_info(self, series_url):
        """
        دریافت لیست قسمت ها و لینک های آن ها بدون پخش ویدیو.
        """
        try:
            logger.info(f"Fetching series info from {series_url}")
            response = self.session.get(series_url, timeout=20)
            if response.status_code != 200:
                logger.error(f"Failed to fetch page: {response.status_code}")
                return []

            soup = BeautifulSoup(response.text, 'html.parser')
            
            # پیدا کردن تمام لینک های مربوط به قسمت ها
            # معمولا لینک قسمت ها در تگ های a با کلاس خاص یا data attributes هستند
            # این الگو ممکن است بسته به تغییرات UI سایت نماوا نیاز به آپدیت داشته باشد
            episodes_links = []
            
            # جستجو برای لینک های داخل صفحه (روش عمومی)
            links = soup.find_all('a', href=True)
            for link in links:
                href = link['href']
                if '/episode/' in href or 'episodes' in href:
                    # ساخت لینک کامل اگر relative بود
                    full_link = href if href.startswith('http') else f"https://www.namava.ir{href}"
                    episodes_links.append(full_link)
            
            # حذف لینک های تکراری
            unique_episodes = list(dict.fromkeys(episodes_links))
            logger.info(f"Found {len(unique_episodes)} episodes.")
            return unique_episodes

        except Exception as e:
            logger.error(f"Error fetching episodes: {e}")
            return []

    def extract_m3u8_from_episode(self, episode_url):
        """
        استخراج لینک M3U8 از یک صفحه قسمت خاص.
        """
        try:
            logger.info(f"Extracting m3u8 from {episode_url}")
            response = self.session.get(episode_url, timeout=20)
            if response.status_code != 200:
                return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # جستجو در تگ های اسکریپت برای پیدا کردن لینک M3U8
            scripts = soup.find_all('script')
            for script in scripts:
                if script.string and 'm3u8' in script.string:
                    # الگوی دقیق تر برای پیدا کردن لینک های HLS
                    match = re.search(r'"(https?://[^"]+\.m3u8[^"]*)"', script.string)
                    if match:
                        return match.group(1)
                    
                    # گاهی اوقات لینک ها در آبجکت های JSON داخل اسکریپت هستند
                    # تلاش برای پیدا کردن pattern های دیگر
                    matches = re.findall(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                    if matches:
                        # برگرداندن اولین لینک معترب
                        for url in matches:
                            if url.startswith('http'):
                                return url

            # اگر روش بالا جواب نداد، شاید لازم باشه از video tag استفاده کنیم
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
        دانلود و تبدیل M3U8 به MP4 با استفاده از yt-dlp
        """
        try:
            logger.info("Starting download with yt-dlp...")
            ydl_opts = {
                'format': 'best',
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


def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    update.message.reply_text("سلام! 👋\nاسم سریال مورد نظرت رو بفرست تا برات قسمت رندومشو بفرستم.\n\n⬇️ مثال:\nسریال پایتخت")

def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip().lower()
    
    # چک کردن اینکه آیا کاربر نامی فرستاده یا نه
    if not user_input:
        return

    # اینجا می توانیم منطق تطبیق نام را پیچیده تر کنیم
    # اما برای سادگی، فرض می کنیم کاربر فقط یک نام می فرستد
    # و ما از URL ثابتی که در متغیر محیطی داریم استفاده می کنیم
    
    # اگر بخواهید چند سریال مختلف داشته باشید، باید mapping ایجاد کنید
    # فعلا فرض می کنیم یک سریال اصلی داریم
    
    series_url = os.getenv('NAMAVA_URL')
    if not series_url:
        update.message.reply_text("خطا: لینک سریال در سرور تنظیم نشده است.")
        return

    downloader = NamavaSeriesDownloader()
    
    update.message.reply_text("🔍 در حال جستجوی قسمت ها...")
    
    # 1. دریافت لیست قسمت ها
    episodes = downloader.get_episodes_info(series_url)
    
    if not episodes:
        update.message.reply_text("😕 متاسفانه قسمت هایی یافت نشد. لطفا لینک سریال را چک کنید.")
        return

    # 2. انتخاب یک قسمت رندوم
    random_episode = episodes[0] # فعلا اولین قسمت را برمیگردانیم چون لینک ها ممکن است ترتیب نداشته باشند
    # اگر لیست طولانی است، می توانید از random.choice استفاده کنید
    # import random
    # random_episode = random.choice(episodes)

    update.message.reply_text(f"🎬 در حال آماده سازی قسمت {random_episode.split('/')[-1]}...")
    
    # 3. استخراج لینک M3U8
    m3u8_link = downloader.extract_m3u8_from_episode(random_episode)
    
    if not m3u8_link:
        update.message.reply_text("😞 نتوانستم لینک دانلود را پیدا کنم. ممکن است DRM فعال باشد یا ساختار صفحه تغییر کرده باشد.")
        return

    # 4. دانلود فایل
    file_path = f"{int(time.time())}.mp4"
    update.message.reply_text("⬇️ در حال دانلود فایل...")
    
    success = downloader.download_episode_to_mp4(m3u8_link, file_path)
    
    if not success:
        update.message.reply_text("😞 خطا در دانلود فایل.")
        return

    # 5. آپلود در تلگرام
    try:
        update.message.reply_chat_action(action='upload_video')
        
        with open(file_path, 'rb') as photo:
            update.message.reply_video(photo, caption=f"🎥 قسمت رندوم سریال درخواستی شما\n\n📺 {user_input} #Namava")
        
        # پاک کردن فایل پس از آپلود
        os.remove(file_path)
        
    except Exception as e:
        logger.error(f"Upload error: {e}")
        update.message.reply_text("😞 خطا در آپلود فایل.")

def main():
    # خواندن توکن از متغیرهای محیطی
    token = os.getenv('BOT_TOKEN')
    if not token:
        raise ValueError("BOT_TOKEN environment variable is not set")

    app = Application.builder().token(token).build()

    # هندلرها
    start_handler = CommandHandler('start', start)
    message_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text)

    app.add_handler(start_handler)
    app.add_handler(message_handler)

    logger.info("Bot is starting...")
    app.run_polling()

if __name__ == '__main__':
    main()
