#!/opt/anaconda3/bin/python
# -*- coding: utf-8 -*-
"""
Bulutta (bddk-haftalik.yml) ve yerelde çalışan kopya — kaynak: yerel "bddk veri çekme" projesi (11.12.2026'da depoya alındı).
BDDK_BASSIZ=1: pencere açmadan · BDDK_INDIR: indirme klasörü (varsayılan: bu klasör)

BDDK Enhanced Manual Scraper USD - Tüm kalemlerle (USD Para Birimi)
"""

import time
import os
import re
import pandas as pd
from datetime import datetime, timedelta
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
try:
    from webdriver_manager.chrome import ChromeDriverManager
except ImportError:      # bulutta kurulmaz; sürücüyü Selenium Manager bulur
    ChromeDriverManager = None
from selenium.webdriver.chrome.options import Options
import logging

# Logging ayarları
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class BDDKEnhancedScraperUSD:
    def __init__(self):
        self.driver = None
        self.wait = None
        self.base_url = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"
        
    def setup_driver(self):
        """Chrome driver'ı kurulum ve ayarlar"""
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-gpu")
        chrome_options.add_argument("--window-size=1920,1080")
        # Bulut (GitHub Actions): pencere açmadan çalışır. BDDK_BASSIZ=1 ile açılır; yerelde pencereli kalır.
        if os.environ.get("BDDK_BASSIZ"):
            chrome_options.add_argument("--headless=new")

        # İndirme dizinini proje klasörüne ayarla
        download_dir = os.environ.get("BDDK_INDIR") or os.path.dirname(os.path.abspath(__file__))
        prefs = {
            "download.default_directory": download_dir,
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
        }
        chrome_options.add_experimental_option("prefs", prefs)
        
        # Fix chromedriver path issue
        try:
            if os.environ.get("BDDK_BASSIZ"):
                raise RuntimeError("bulut: sürücüyü Selenium kendi bulur")
            driver_path = ChromeDriverManager().install()
            # ChromeDriverManager bazen yanlış dosya döndürüyor
            # Aynı klasörde gerçek "chromedriver" executable'ı ara
            driver_dir = os.path.dirname(driver_path)
            real_driver = os.path.join(driver_dir, "chromedriver")
            if os.path.exists(real_driver):
                driver_path = real_driver
            # Executable iznini garantile
            try:
                os.chmod(driver_path, 0o755)
            except Exception:
                pass
            logger.info(f"Chromedriver path: {driver_path}")
            service = Service(driver_path)
        except Exception as e:
            logger.error(f"ChromeDriverManager hatası: {e}")
            # Fallback to system chromedriver
            service = Service()
        
        self.driver = webdriver.Chrome(service=service, options=chrome_options)
        self.wait = WebDriverWait(self.driver, 20)
        logger.info("Chrome driver başlatıldı")
        
    def navigate_to_site(self):
        """BDDK sitesine git"""
        self.driver.get(self.base_url)
        logger.info(f"Siteye gidildi: {self.base_url}")
        time.sleep(5)
        try:      # tanı: sayfa gerçekten açıldı mı (bulutta engel / farklı sayfa gelirse günlükte görünsün)
            govde = self.driver.find_element(By.TAG_NAME, "body").text
            logger.info(f"TANI: başlık={self.driver.title!r} · kaynak {len(self.driver.page_source)} karakter · "
                        f"adres={self.driver.current_url} · metin={' '.join(govde.split())[:260]!r}")
        except Exception as e:
            logger.info(f"TANI: sayfa okunamadı — {type(e).__name__}: {str(e)[:160]}")
        
    def select_menkul_kiymet_categories(self):
        """Menkul Kıymet Portföyü kategorilerini seç"""
        try:
            # Menkul Kıymet Portföyü tablosuna gir
            menkul_kiymet_table_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[3]/td/div/div[1]/span"
            menkul_kiymet_table_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, menkul_kiymet_table_xpath))
            )
            menkul_kiymet_table_element.click()
            logger.info("Menkul Kıymet Portföyü tablosuna girildi")
            time.sleep(3)
            
            # Menkul Kıymet Portföyü - 1. kategori
            menkul_kiymet_1_xpath = "/html/body/div[5]/div/div/div[2]/div/div[4]/table[1]/tbody/tr[1]/td/div/div[1]/span"
            menkul_kiymet_1_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, menkul_kiymet_1_xpath))
            )
            menkul_kiymet_1_element.click()
            logger.info("Menkul Kıymet Portföyü - 1. kategori seçildi")
            time.sleep(2)
            
            # Menkul Kıymet Portföyü - 2. kategori
            menkul_kiymet_2_xpath = "/html/body/div[5]/div/div/div[2]/div/div[4]/table[1]/tbody/tr[3]/td/div/div[1]/span"
            menkul_kiymet_2_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, menkul_kiymet_2_xpath))
            )
            menkul_kiymet_2_element.click()
            logger.info("Menkul Kıymet Portföyü - 2. kategori seçildi")
            time.sleep(2)
            
            # Ana tabloya geri dön
            back_to_main_xpath = "/html/body/div[5]/div/div/div[2]/div/div[4]/div"
            back_to_main_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, back_to_main_xpath))
            )
            self.driver.execute_script("arguments[0].click();", back_to_main_button)
            logger.info("Ana tabloya geri dönüldü")
            time.sleep(3)
            
        except Exception as e:
            logger.error(f"Menkul Kıymet Portföyü kategorileri seçilirken hata: {e}")
            
    def select_diger_bilanco_kalemleri_1(self):
        """Diğer Bilanço Kalemleri - 1. grup"""
        try:
            # Diğer Bilanço Kalemleri tablosuna gir
            diger_bilanco_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[5]/td/div/div[1]/span"
            diger_bilanco_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, diger_bilanco_xpath))
            )
            diger_bilanco_element.click()
            logger.info("Diğer Bilanço Kalemleri tablosuna girildi")
            time.sleep(3)
            
            # Diğer Bilanço Kalemleri - 1. kategori
            diger_bilanco_1_xpath = "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[5]/td/div/div[1]/span"
            diger_bilanco_1_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, diger_bilanco_1_xpath))
            )
            diger_bilanco_1_element.click()
            logger.info("Diğer Bilanço Kalemleri - 1. kategori seçildi")
            time.sleep(2)
            
            # Diğer Bilanço Kalemleri - 2. kategori
            diger_bilanco_2_xpath = "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[7]/td/div/div[1]/span"
            diger_bilanco_2_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, diger_bilanco_2_xpath))
            )
            diger_bilanco_2_element.click()
            logger.info("Diğer Bilanço Kalemleri - 2. kategori seçildi")
            time.sleep(2)
            
            # Ana tabloya geri dön
            back_to_main_xpath = "/html/body/div[5]/div/div/div[2]/div/div[6]/div"
            back_to_main_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, back_to_main_xpath))
            )
            self.driver.execute_script("arguments[0].click();", back_to_main_button)
            logger.info("Ana tabloya geri dönüldü")
            time.sleep(3)
            
        except Exception as e:
            logger.error(f"Diğer Bilanço Kalemleri - 1. grup seçilirken hata: {e}")
            
    def select_credits_categories(self):
        """Krediler kategorilerini seç - Yeni kalemler"""
        try:
            # Krediler tablosuna gir
            krediler_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[1]/td/div/div[1]"
            krediler_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, krediler_xpath))
            )
            krediler_element.click()
            logger.info("Krediler tablosuna girildi")
            time.sleep(3)
            
            # Yeni krediler kalemleri
            credits_xpaths = [
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[1]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[2]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[4]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[5]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[6]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[7]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[10]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[16]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[21]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[2]/table[1]/tbody/tr[22]/td/div/div[1]/span"
            ]
            
            for i, xpath in enumerate(credits_xpaths, 1):
                element = self.wait.until(
                    EC.presence_of_element_located((By.XPATH, xpath))
                )
                self.driver.execute_script("arguments[0].click();", element)
                logger.info(f"Krediler - {i}. kategori seçildi")
                time.sleep(2)
            
            # Ana tabloya geri dön
            back_to_main_xpath = "/html/body/div[5]/div/div/div[2]/div/div[2]/div"
            back_to_main_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, back_to_main_xpath))
            )
            self.driver.execute_script("arguments[0].click();", back_to_main_button)
            logger.info("Ana tabloya geri dönüldü")
            time.sleep(3)
            
        except Exception as e:
            logger.error(f"Krediler kategorileri seçilirken hata: {e}")
            
    def select_mevduat_categories(self):
        """Mevduat kategorilerini seç - Yeni kalemler"""
        try:
            # Mevduat tablosuna gir
            mevduat_table_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[4]/td/div/div[1]/span"
            mevduat_table_element = self.wait.until(
                EC.presence_of_element_located((By.XPATH, mevduat_table_xpath))
            )
            self.driver.execute_script("arguments[0].click();", mevduat_table_element)
            logger.info("Mevduat tablosuna girildi")
            time.sleep(3)
            
            # Yeni mevduat kalemleri
            mevduat_xpaths = [
                "/html/body/div[5]/div/div/div[2]/div/div[5]/table[1]/tbody/tr[1]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[5]/table[1]/tbody/tr[2]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[5]/table[1]/tbody/tr[5]/td/div/div[1]/span"
            ]
            
            for i, xpath in enumerate(mevduat_xpaths, 1):
                element = self.wait.until(
                    EC.presence_of_element_located((By.XPATH, xpath))
                )
                self.driver.execute_script("arguments[0].click();", element)
                logger.info(f"Mevduat - {i}. kategori seçildi")
                time.sleep(2)
            
            # Ana tabloya geri dön
            back_to_main_xpath = "/html/body/div[5]/div/div/div[2]/div/div[5]/div"
            back_to_main_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, back_to_main_xpath))
            )
            self.driver.execute_script("arguments[0].click();", back_to_main_button)
            logger.info("Ana tabloya geri dönüldü")
            time.sleep(3)
            
        except Exception as e:
            logger.error(f"Mevduat kategorileri seçilirken hata: {e}")
            
    def select_diger_bilanco_kalemleri_2(self):
        """Diğer Bilanço Kalemleri - 2. grup"""
        try:
            # Diğer Bilanço Kalemleri tablosuna gir
            diger_bilanco_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[5]/td/div/div[1]/span"
            diger_bilanco_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, diger_bilanco_xpath))
            )
            diger_bilanco_element.click()
            logger.info("Diğer Bilanço Kalemleri tablosuna girildi")
            time.sleep(3)
            
            # Diğer Bilanço Kalemleri - 2. grup kalemleri
            diger_bilanco_2_xpaths = [
                "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[10]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[12]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[13]/td/div/div[1]/span",
                "/html/body/div[5]/div/div/div[2]/div/div[6]/table[1]/tbody/tr[14]/td/div/div[1]/span"
            ]
            
            for i, xpath in enumerate(diger_bilanco_2_xpaths, 1):
                element = self.wait.until(
                    EC.presence_of_element_located((By.XPATH, xpath))
                )
                self.driver.execute_script("arguments[0].click();", element)
                logger.info(f"Diğer Bilanço Kalemleri - 2. grup {i}. kategori seçildi")
                time.sleep(2)
            
            # Ana tabloya geri dön
            back_to_main_xpath = "/html/body/div[5]/div/div/div[2]/div/div[6]/div"
            back_to_main_button = self.wait.until(
                EC.presence_of_element_located((By.XPATH, back_to_main_xpath))
            )
            self.driver.execute_script("arguments[0].click();", back_to_main_button)
            logger.info("Ana tabloya geri dönüldü")
            time.sleep(3)
            
        except Exception as e:
            logger.error(f"Diğer Bilanço Kalemleri - 2. grup seçilirken hata: {e}")
            
    def select_mevduat_final(self):
        """Mevduat - Son kalem"""
        try:
            # Mevduat tablosuna gir
            mevduat_table_xpath = "/html/body/div[5]/div/div/div[2]/div/div[1]/table/tbody/tr[4]/td/div/div[1]/span"
            mevduat_table_element = self.wait.until(
                EC.presence_of_element_located((By.XPATH, mevduat_table_xpath))
            )
            self.driver.execute_script("arguments[0].click();", mevduat_table_element)
            logger.info("Mevduat tablosuna girildi")
            time.sleep(3)
            
            # Son mevduat kalemi
            mevduat_final_xpath = "/html/body/div[5]/div/div/div[2]/div/div[5]/table[1]/tbody/tr[12]/td/div/div[1]/span"
            mevduat_final_element = self.wait.until(
                EC.presence_of_element_located((By.XPATH, mevduat_final_xpath))
            )
            self.driver.execute_script("arguments[0].click();", mevduat_final_element)
            logger.info("Mevduat - Son kalem seçildi")
            time.sleep(2)
            
        except Exception as e:
            logger.error(f"Mevduat - Son kalem seçilirken hata: {e}")
            
    def set_currency_usd(self):
        """Para birimini USD olarak seç"""
        try:
            # Para birimi dropdown'ını bul
            currency_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[3]/td[2]/div/select"
            currency_select = self.wait.until(
                EC.presence_of_element_located((By.XPATH, currency_xpath))
            )
            
            # Select objesi oluştur
            currency_dropdown = Select(currency_select)
            
            # Önce tüm seçili olanları kaldır
            currency_dropdown.deselect_all()
            logger.info("Tüm para birimleri seçimden kaldırıldı")
            time.sleep(1)
            
            # Şimdi sadece USD'yi seç
            usd_option_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[3]/td[2]/div/select/option[2]"
            usd_option = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, usd_option_xpath))
            )
            usd_option.click()
            logger.info("USD seçeneği tıklandı")
            
            time.sleep(1)
            
            # Kontrol: Seçili para birimini logla
            selected_options = currency_dropdown.all_selected_options
            selected_currencies = [opt.text for opt in selected_options]
            logger.info(f"Seçili para birimleri: {', '.join(selected_currencies)}")
            time.sleep(2)
            
        except Exception as e:
            logger.error(f"Para birimi seçme hatası: {e}")
            raise
            
    def set_end_date(self):
        """Bitiş tarihini ayarla (en son veri)"""
        try:
            # Bitiş tarihi dropdown'ını bul
            end_date_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[2]/td[2]/select"
            end_date_select = self.wait.until(
                EC.presence_of_element_located((By.XPATH, end_date_xpath))
            )
            
            # Select objesi oluştur
            end_date_dropdown = Select(end_date_select)
            
            # İlk seçeneği seç (en son veri)
            end_date_dropdown.select_by_index(0)
            selected_option = end_date_dropdown.first_selected_option
            logger.info(f"Bitiş tarihi seçildi: {selected_option.text}")
            time.sleep(2)
            
        except Exception as e:
            logger.error(f"Bitiş tarihi ayarlama hatası: {e}")
            raise
            
    def get_current_week_and_year(self):
        """Mevcut hafta numarasını ve yılı al"""
        try:
            # Bitiş tarihi dropdown'ından mevcut hafta numarasını al
            end_date_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[2]/td[2]/select"
            end_date_select = self.wait.until(
                EC.presence_of_element_located((By.XPATH, end_date_xpath))
            )
            
            end_date_dropdown = Select(end_date_select)
            current_option = end_date_dropdown.first_selected_option
            
            # Hafta numarasını ve yılı çıkar (örnek: "26.09.2025 (37.Hafta)" -> hafta=37, yıl=2025)
            import re
            option_text = current_option.text
            
            week_match = re.search(r'\((\d+)\.Hafta\)', option_text)
            year_match = re.search(r'\.(\d{4})\s', option_text)
            
            week_number = int(week_match.group(1)) if week_match else 37
            current_year = int(year_match.group(1)) if year_match else datetime.now().year
            
            logger.info(f"Mevcut hafta numarası: {week_number}, Yıl: {current_year}")
            return week_number, current_year
                
        except Exception as e:
            logger.error(f"Hafta numarası alma hatası: {e}")
            return 37, datetime.now().year
            
    def set_start_date(self):
        """Başlangıç tarihini ayarla (bir önceki yıl aynı hafta)"""
        try:
            # Mevcut hafta numarasını ve yılı al
            current_week, current_year = self.get_current_week_and_year()
            target_year = current_year - 1  # Bir önceki yıl
            logger.info(f"Aranacak hafta numarası: {current_week}, Hedef yıl: {target_year}")
            
            # Başlangıç tarihi dropdown'ını bul
            start_date_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[1]/td[2]/select"
            start_date_select = self.wait.until(
                EC.presence_of_element_located((By.XPATH, start_date_xpath))
            )
            
            # Select objesi oluştur
            start_date_dropdown = Select(start_date_select)
            
            # Mevcut seçenekleri listele
            options = start_date_dropdown.options
            logger.info(f"Başlangıç tarihi seçenekleri: {len(options)} adet")
            
            # Önce tam eşleşme ara (aynı hafta, bir önceki yıl)
            # Dropdown formatı: "DD.MM.YYYY (W).Hafta)" veya "DD.MM.YYYY (W.Hafta)"
            target_week_found = False
            for i, option in enumerate(options):
                option_text = option.text
                # Her iki format için de kontrol et
                if str(target_year) in option_text and (f"({current_week}).Hafta)" in option_text or f"({current_week}.Hafta)" in option_text):
                    start_date_dropdown.select_by_index(i)
                    logger.info(f"Başlangıç tarihi seçildi: {option_text}")
                    target_week_found = True
                    break
            
            # Eğer tam eşleşme bulunamazsa, hedef yılda en yakın haftayı bul
            if not target_week_found:
                logger.info(f"Tam eşleşme bulunamadı, {target_year} yılında en yakın hafta aranıyor...")
                
                # Önce aynı hafta numarasını farklı formatla ara
                for i, option in enumerate(options):
                    option_text = option.text
                    if str(target_year) in option_text and (f"({current_week})." in option_text or f"({current_week}." in option_text):
                        start_date_dropdown.select_by_index(i)
                        logger.info(f"Başlangıç tarihi seçildi ({current_week}. hafta): {option_text}")
                        target_week_found = True
                        break
                
                # Eğer hala bulunamazsa, hedef yılda herhangi bir hafta ara
                if not target_week_found:
                    for i, option in enumerate(options):
                        option_text = option.text
                        if str(target_year) in option_text:
                            start_date_dropdown.select_by_index(i)
                            logger.info(f"Başlangıç tarihi seçildi ({target_year}): {option_text}")
                            target_week_found = True
                            break
            
            # Eğer hala bulunamazsa, son seçeneği seç
            if not target_week_found:
                if len(options) > 1:
                    start_date_dropdown.select_by_index(len(options) - 1)
                    logger.info(f"Başlangıç tarihi seçildi (son seçenek): {options[-1].text}")
                else:
                    start_date_dropdown.select_by_index(0)
                    logger.info("Başlangıç tarihi seçildi (tek seçenek)")
            
            time.sleep(2)
            
        except Exception as e:
            logger.error(f"Başlangıç tarihi ayarlama hatası: {e}")
            raise
            
            
    def set_columns(self):
        """Sütunları seç (TP, YP, Toplam) - TP ve YP'yi Command+Click ile ekle, Toplam'a dokunma"""
        try:
            actions = ActionChains(self.driver)
            
            # TP sütunu - Command+Click ile ekle
            tp_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[4]/td[2]/div/select/option[1]"
            tp_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, tp_xpath))
            )
            actions.key_down(Keys.COMMAND).click(tp_element).key_up(Keys.COMMAND).perform()
            logger.info("TP sütunu Command+Click ile eklendi")
            time.sleep(1)
            
            # YP sütunu - Command+Click ile ekle
            yp_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/table/tbody/tr[4]/td[2]/div/select/option[2]"
            yp_element = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, yp_xpath))
            )
            actions.key_down(Keys.COMMAND).click(yp_element).key_up(Keys.COMMAND).perform()
            logger.info("YP sütunu Command+Click ile eklendi")
            time.sleep(2)
            
            # Toplam zaten seçili olduğu için dokunmuyoruz
            logger.info("Toplam sütunu zaten seçili (değiştirilmedi)")
            
        except Exception as e:
            logger.error(f"Sütunlar ayarlanırken hata: {e}")
            
    def select_parties(self):
        """Sağ taraftaki tablodan tarafları seç"""
        try:
            # Tarafları seç
            party_xpaths = [
                "/html/body/div[5]/div/div/div[4]/div/table/tbody/tr[4]/td[2]/span",
                "/html/body/div[5]/div/div/div[4]/div/table/tbody/tr[5]/td[2]/span",
                "/html/body/div[5]/div/div/div[4]/div/table/tbody/tr[6]/td[2]/span",
                "/html/body/div[5]/div/div/div[4]/div/table/tbody/tr[8]/td/span"
            ]
            
            for i, xpath in enumerate(party_xpaths, 1):
                element = self.wait.until(
                    EC.presence_of_element_located((By.XPATH, xpath))
                )
                self.driver.execute_script("arguments[0].click();", element)
                logger.info(f"Taraf {i} seçildi")
                time.sleep(1)
            
        except Exception as e:
            logger.error(f"Taraflar seçilirken hata: {e}")
            
    def generate_report(self):
        """Raporu oluştur"""
        try:
            # Rapor butonu XPath'i
            report_button_xpath = "/html/body/div[5]/div/div/div[3]/div[1]/div/div[2]/button"
            
            report_button = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, report_button_xpath))
            )
            report_button.click()
            logger.info("Rapor butonu tıklandı - Excel indirme sayfası açılacak")
            time.sleep(10)
            
        except Exception as e:
            logger.error(f"Rapor oluşturulurken hata: {e}")
            
    def download_excel(self):
        """Excel dosyasını indir ve bddk_krediler_USD_TARIH.xlsx olarak yeniden adlandır"""
        try:
            download_dir = os.environ.get("BDDK_INDIR") or os.path.dirname(os.path.abspath(__file__))

            # İndirmeden önce mevcut HaftalikBulten dosyalarını kaydet
            existing_files = set(
                f for f in os.listdir(download_dir)
                if f.startswith("HaftalikBulten") and f.endswith(".xls")
            )

            # Excel indirme butonu XPath'i
            excel_download_xpath = "/html/body/div[5]/div/div/div[3]/div[2]/div[2]/div/div[1]/div[1]/button[1]"

            # Excel indirme butonunu bul ve tıkla
            excel_button = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, excel_download_xpath))
            )
            excel_button.click()
            logger.info("Excel indirme butonu tıklandı")

            # İndirme işleminin tamamlanmasını bekle (max 30 saniye)
            logger.info("Excel dosyası indiriliyor...")
            new_file = None
            for _ in range(30):
                time.sleep(1)
                current_files = set(
                    f for f in os.listdir(download_dir)
                    if f.startswith("HaftalikBulten") and f.endswith(".xls")
                )
                new_files = current_files - existing_files
                if new_files:
                    new_file = new_files.pop()
                    break

            if not new_file:
                # Belki mevcut dosyanın üzerine yazdı, en yeni dosyayı al
                all_bulten = [
                    f for f in os.listdir(download_dir)
                    if f.startswith("HaftalikBulten") and f.endswith(".xls")
                ]
                if all_bulten:
                    all_bulten.sort(
                        key=lambda f: os.path.getmtime(os.path.join(download_dir, f)),
                        reverse=True
                    )
                    new_file = all_bulten[0]

            if new_file:
                # Yeni dosya adı oluştur
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                new_name = f"bddk_krediler_USD_{timestamp}.xlsx"
                src = os.path.join(download_dir, new_file)
                dst = os.path.join(download_dir, new_name)

                # İndirilen dosyayı .xlsx'e dönüştür ve temizle
                try:
                    sheets = self._convert_bddk_file(src)
                    self._write_clean_excel(dst, sheets)
                    os.remove(src)
                    logger.info(f"Dosya temizlenip dönüştürüldü: {new_name}")
                except Exception as e2:
                    logger.warning(f"Dönüştürme hatası: {e2}")
                    # Son çare: dosyayı olduğu gibi bırak
                    import shutil
                    shutil.move(src, dst)
                    logger.info(f"Dosya olduğu gibi taşındı: {new_name}")

                # Eski HaftalikBulten dosyalarını temizle
                for f in os.listdir(download_dir):
                    if f.startswith("HaftalikBulten") and f.endswith(".xls"):
                        os.remove(os.path.join(download_dir, f))
                        logger.info(f"Eski dosya silindi: {f}")

                print(f"BAŞARILI: {new_name}")  # stdout'a yaz - dashboard görsün
                self.ok = True   # dosya gerçekten üretildi
            else:
                logger.warning("İndirilen dosya bulunamadı!")

        except Exception as e:
            logger.error(f"Excel indirme hatası: {e}")

    def _convert_bddk_file(self, src):
        """BDDK indirilen dosyayı (xls veya HTML-xls) okur ve sheet dict döndürür."""
        try:
            return pd.read_excel(src, sheet_name=None, engine='xlrd', header=None)
        except Exception:
            pass
        dfs = pd.read_html(src, encoding='utf-8', header=None, thousands=None)
        if not dfs:
            raise ValueError("HTML tablosu bulunamadi")
        return {f"Sheet{i+1}" if i > 0 else "Veri": df for i, df in enumerate(dfs)}

    def _clean_dataframe(self, raw_df):
        """Cok satirli BDDK basligini duzlestirir, sayilari temizler."""
        if raw_df.empty:
            return raw_df
        df = raw_df.copy().fillna('').astype(str)

        date_pattern = re.compile(r'^\s*\d{1,2}[./]\d{1,2}[./]\d{4}\s*$')
        data_start = None
        for i in range(len(df)):
            val = str(df.iloc[i, 0]).strip()
            if date_pattern.match(val):
                data_start = i
                break

        if data_start is None or data_start == 0:
            return raw_df

        header_rows = df.iloc[:data_start].values.tolist()
        data_rows = df.iloc[data_start:].copy()
        n_cols = df.shape[1]

        unnamed_pattern = re.compile(r'^Unnamed:\s*\d+$', re.IGNORECASE)
        new_headers = []
        for col in range(n_cols):
            parts = []
            for row in header_rows:
                v = str(row[col]).strip()
                if v and v.lower() not in ('nan', 'none', '') and not unnamed_pattern.match(v):
                    if v not in parts:
                        parts.append(v)
            header = ' / '.join(parts) if parts else f"Kolon_{col+1}"
            if col == 0:
                header = "Tarih"
            new_headers.append(header)

        seen = {}
        unique_headers = []
        for h in new_headers:
            if h in seen:
                seen[h] += 1
                unique_headers.append(f"{h}_{seen[h]}")
            else:
                seen[h] = 0
                unique_headers.append(h)

        result_cols = {}
        for col_idx in range(n_cols):
            header = unique_headers[col_idx]
            values = data_rows.iloc[:, col_idx].tolist()
            if col_idx == 0:
                result_cols[header] = [str(v).strip() for v in values]
            else:
                parsed = [self._parse_number(str(v).strip()) for v in values]
                result_cols[header] = pd.Series(parsed, dtype='float64')

        return pd.DataFrame(result_cols)

    def _parse_number(self, val_str):
        """TR formatındaki ('1.234,56') sayıyı float'a çevirir."""
        if not val_str or val_str.lower() in ('nan', 'none', '-', ''):
            return None
        s = val_str.strip().replace('\xa0', '').replace(' ', '')
        if ',' in s and '.' in s:
            s = s.replace('.', '').replace(',', '.')
        elif ',' in s:
            s = s.replace(',', '.')
        elif '.' in s:
            parts = s.split('.')
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
                s = s.replace('.', '')
        try:
            return float(s)
        except (ValueError, TypeError):
            return None

    def _write_clean_excel(self, dst, sheets):
        """Temizlenmiş sheet'leri Excel'e yazar."""
        with pd.ExcelWriter(dst, engine='openpyxl') as writer:
            for sname, raw_df in sheets.items():
                cleaned = self._clean_dataframe(raw_df)
                safe_name = str(sname)[:31]
                cleaned.to_excel(writer, sheet_name=safe_name, index=False)

    def run(self):
        """Ana çalıştırma fonksiyonu"""
        try:
            logger.info("BDDK Enhanced scraper USD başlatılıyor...")
            
            self.setup_driver()
            self.navigate_to_site()
            
            # Adım adım işlemler - Yeni sıralama
            self.select_menkul_kiymet_categories()    # Menkul Kıymet Portföyü
            self.select_diger_bilanco_kalemleri_1()   # Diğer Bilanço Kalemleri - 1. grup
            self.select_credits_categories()          # Krediler - Yeni kalemler
            self.select_mevduat_categories()          # Mevduat - Yeni kalemler
            self.select_diger_bilanco_kalemleri_2()   # Diğer Bilanço Kalemleri - 2. grup
            self.select_mevduat_final()               # Mevduat - Son kalem
            self.set_currency_usd()                   # Para birimini USD olarak seç
            self.set_end_date()
            self.set_start_date()
            self.set_columns()
            self.select_parties()
            self.generate_report()
            self.download_excel()
            
            logger.info("Enhanced scraping USD işlemi tamamlandı!")
            
        except Exception as e:
            logger.error(f"Genel hata: {e}")
            
        finally:
            # Driver'ı kapatma (indirme tamamlanana kadar bekle)
            logger.info("Tarayıcı 10 saniye açık kalacak...")
            time.sleep(10)
            if self.driver:
                self.driver.quit()
                logger.info("Driver kapatıldı")

if __name__ == "__main__":
    scraper = BDDKEnhancedScraperUSD()
    scraper.run()
    import sys
    sys.exit(0 if getattr(scraper, 'ok', False) else 1)   # dosya yoksa 1: bddk_otomatik.sh yeniden dener, dashboard hata gösterir

